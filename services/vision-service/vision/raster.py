"""Pixel grids, tiled prediction and conversion of masks to polygons."""

import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import shapely
from affine import Affine
from pyproj import CRS, Transformer
from rasterio.features import geometry_mask, shapes, sieve
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

WGS84 = CRS.from_epsg(4326)


def to_crs(geometry: BaseGeometry, crs: CRS) -> BaseGeometry:
    """Project a WGS84 geometry."""
    transformer = Transformer.from_crs(WGS84, crs, always_xy=True)
    return shapely.transform(geometry, transformer.transform, interleaved=False)


@dataclass(frozen=True)
class Grid:
    crs: CRS
    transform: Affine
    height: int
    width: int

    @property
    def pixel_km2(self) -> float:
        return abs(self.transform.a * self.transform.e) / 1e6

    def crop(self, rows: slice, columns: slice) -> "Grid":
        return Grid(
            self.crs,
            self.transform @ Affine.translation(columns.start, rows.start),
            rows.stop - rows.start,
            columns.stop - columns.start,
        )

    def inside(self, geometry: BaseGeometry) -> np.ndarray:
        """True for pixels whose centre falls in a WGS84 geometry."""
        local = to_crs(geometry, self.crs)
        return geometry_mask([local], (self.height, self.width), self.transform, invert=True)


def utm_crs(longitude: float, latitude: float) -> CRS:
    zone = min(int((longitude + 180) // 6) + 1, 60)
    return CRS.from_epsg((32600 if latitude >= 0 else 32700) + zone)


def grid_for(geometry: BaseGeometry, resolution: float = 10.0) -> Grid:
    """UTM grid covering a WGS84 geometry, aligned to whole pixels like Sentinel-2 tiles."""
    crs = utm_crs(geometry.centroid.x, geometry.centroid.y)
    local = to_crs(geometry, crs)
    west, south, east, north = local.bounds
    left, top = math.floor(west / resolution), math.ceil(north / resolution)
    right, bottom = math.ceil(east / resolution), math.floor(south / resolution)
    transform = Affine(resolution, 0, left * resolution, 0, -resolution, top * resolution)
    return Grid(crs, transform, top - bottom, right - left)


def bounding_window(mask: np.ndarray) -> tuple[slice, slice]:
    """Smallest window holding every True pixel of a mask that has at least one."""
    rows, columns = np.flatnonzero(mask.any(axis=1)), np.flatnonzero(mask.any(axis=0))
    return slice(int(rows[0]), int(rows[-1]) + 1), slice(int(columns[0]), int(columns[-1]) + 1)


def tile_starts(length: int, tile: int, overlap: int) -> list[int]:
    """Start offsets that cover a side, with the last tile flush to the edge."""
    if length <= tile:
        return [0]
    return [*range(0, length - tile, tile - overlap), length - tile]


def tiles(height: int, width: int, tile: int, overlap: int) -> Iterator[tuple[int, int]]:
    for top in tile_starts(height, tile, overlap):
        for left in tile_starts(width, tile, overlap):
            yield top, left


def predict_tiled(
    image: np.ndarray,
    predict: Callable[[np.ndarray], np.ndarray],
    tile: int = 512,
    overlap: int | None = None,
) -> np.ndarray:
    """Run a fixed-size model over a scene, fading tiles into each other to hide seams."""
    overlap = tile // 8 if overlap is None else overlap
    _, height, width = image.shape
    pad = (max(tile - height, 0), max(tile - width, 0))
    if any(pad):
        image = np.pad(image, ((0, 0), (0, pad[0]), (0, pad[1])), mode="symmetric")

    ramp = np.minimum(np.arange(1, tile + 1), np.arange(tile, 0, -1)).clip(max=max(overlap, 1))
    weight = np.outer(ramp, ramp).astype(np.float32)
    total = np.zeros(image.shape[1:], dtype=np.float32)
    weights = np.zeros_like(total)
    for top, left in tiles(*image.shape[1:], tile, overlap):
        window = np.s_[top : top + tile, left : left + tile]
        total[window] += predict(image[(slice(None), *window)]) * weight
        weights[window] += weight
    return (total / weights)[:height, :width]


def drop_specks(mask: np.ndarray, pixels: int) -> np.ndarray:
    """Remove connected patches smaller than the given number of pixels."""
    cleaned = sieve(mask.astype(np.uint8), size=pixels).astype(bool)
    return cleaned & mask


def mask_to_features(mask: np.ndarray, grid: Grid, tolerance: float = 10.0) -> dict:
    """Vectorise a mask into a WGS84 GeoJSON FeatureCollection with areas in km²."""
    polygons = [
        shape(geometry)
        for geometry, _ in shapes(mask.astype(np.uint8), mask=mask, transform=grid.transform)
    ]
    if not polygons:
        return {"type": "FeatureCollection", "features": []}
    frame = gpd.GeoDataFrame(geometry=polygons, crs=grid.crs)
    frame["area_km2"] = (frame.area / 1e6).round(4)
    frame["geometry"] = frame.simplify(tolerance)
    frame = frame[~frame.is_empty].sort_values("area_km2", ascending=False)
    frame = frame.to_crs(WGS84)
    frame["geometry"] = frame.geometry.set_precision(1e-5)
    frame = frame[~frame.is_empty].reset_index(drop=True)
    return frame.to_geo_dict(drop_id=True)
