"""Read cloud-masked reflectance for an area straight from cloud-optimised GeoTIFFs."""

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
import rasterio
from affine import Affine
from rasterio.enums import Resampling
from rasterio.errors import RasterioIOError
from rasterio.io import MemoryFile
from rasterio.vrt import WarpedVRT
from rasterio.warp import calculate_default_transform, reproject, transform_bounds

from vision.bands import OPTICAL, REFLECTANCE_SCALE
from vision.catalog import Acquisition, Item
from vision.raster import Grid, bounding_window

logger = logging.getLogger(__name__)

# Scene classes with no usable surface: no data, saturated, shadow, clouds, cirrus.
UNUSABLE = (0, 1, 3, 8, 9, 10)

GDAL_OPTIONS = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "GDAL_HTTP_MAX_RETRY": "4",
    "GDAL_HTTP_RETRY_DELAY": "1",
    "GDAL_HTTP_TIMEOUT": "60",
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
}


@dataclass
class Scene:
    image: np.ndarray  # reflectance, one layer per OPTICAL band
    clear: np.ndarray  # True where the ground is visible


def read_band(url: str, grid: Grid, resampling: Resampling) -> np.ndarray:
    with (
        rasterio.Env(**GDAL_OPTIONS),
        rasterio.open(url) as src,
        WarpedVRT(
            src,
            crs=grid.crs,
            transform=grid.transform,
            height=grid.height,
            width=grid.width,
            resampling=resampling,
            nodata=0,
        ) as vrt,
    ):
        return vrt.read(1)


def read_with_retry(
    url: str, grid: Grid, resampling: Resampling, attempts: int = 6, pause: float = 1.0
) -> np.ndarray:
    """GDAL retries refused requests but not transfers that are cut short."""
    for attempt in range(1, attempts + 1):
        try:
            return read_band(url, grid, resampling)
        except RasterioIOError:
            if attempt == attempts:
                raise
            logger.warning("retrying %s after a failed read", url.rsplit("/", 1)[-1])
            time.sleep(pause * 2 ** (attempt - 1))
    raise AssertionError("unreachable")


def read_item(item: Item, grid: Grid, pool: ThreadPoolExecutor) -> tuple[np.ndarray, np.ndarray]:
    bands = {
        name: pool.submit(
            read_with_retry,
            url,
            grid,
            Resampling.nearest if name == "SCL" else Resampling.bilinear,
        )
        for name, url in item.urls.items()
    }
    numbers = np.stack([bands[name].result() for name in OPTICAL])
    seen = (numbers > 0).all(axis=0)
    clear = seen & ~np.isin(bands["SCL"].result(), UNUSABLE)
    image = (numbers.astype(np.float32) + item.offset) / REFLECTANCE_SCALE
    return np.where(seen, image.clip(min=0), 0), clear


def read_scene(acquisition: Acquisition, grid: Grid) -> Scene:
    """Mosaic the day's tiles, which overlap at their edges but show the same satellite pass.

    Each tile is only read where the earlier ones left a gap.
    """
    image = np.zeros((len(OPTICAL), grid.height, grid.width), dtype=np.float32)
    clear = np.zeros((grid.height, grid.width), dtype=bool)
    seen = np.zeros_like(clear)
    with ThreadPoolExecutor(7) as pool:
        for item in acquisition.items:
            if seen.all():
                break
            window = bounding_window(~seen)
            tile, tile_clear = read_item(item, grid.crop(*window), pool)
            take = ~seen[window] & tile.any(axis=0)
            image[(slice(None), *window)][:, take] = tile[:, take]
            clear[window][take] = tile_clear[take]
            seen[window] |= take
    return Scene(image, clear)


def preview_jpeg(scene: Scene, grid: Grid, longest: int = 1200) -> tuple[bytes, list[float]]:
    """True-colour preview in Web Mercator, with its WGS84 bounds for the map."""
    rgb = scene.image[[OPTICAL.index(b) for b in ("B04", "B03", "B02")]]
    display = (np.clip(rgb / 0.3, 0, 1) ** (1 / 1.6) * 255).astype(np.uint8)
    bounds = rasterio.transform.array_bounds(grid.height, grid.width, grid.transform)
    transform, width, height = calculate_default_transform(
        grid.crs, "EPSG:3857", grid.width, grid.height, *bounds
    )
    shrink = max(max(width, height) / longest, 1)
    size = (3, max(round(height / shrink), 1), max(round(width / shrink), 1))
    transform = transform @ Affine.scale(width / size[2], height / size[1])
    target = np.zeros(size, dtype=np.uint8)
    reproject(
        display,
        target,
        src_transform=grid.transform,
        src_crs=grid.crs,
        dst_transform=transform,
        dst_crs="EPSG:3857",
        resampling=Resampling.average if shrink > 1 else Resampling.bilinear,
    )
    with MemoryFile() as memory:
        with memory.open(
            driver="JPEG", width=size[2], height=size[1], count=3, dtype="uint8", quality=85
        ) as out:
            out.write(target)
        data = memory.read()
    outline = rasterio.transform.array_bounds(size[1], size[2], transform)
    return data, list(transform_bounds("EPSG:3857", "EPSG:4326", *outline))
