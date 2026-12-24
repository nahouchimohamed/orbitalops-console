from datetime import date

import numpy as np
import pytest
import rasterio
from rasterio.errors import RasterioIOError
from rasterio.io import MemoryFile
from shapely.geometry import box

from vision.bands import OPTICAL
from vision.catalog import Acquisition, Item
from vision.raster import grid_for
from vision.scene import preview_jpeg, read_scene, read_with_retry

AREA = box(106.80, -6.12, 106.82, -6.10)


def write_item(folder, grid, name: str, values: dict[str, np.ndarray], offset=0.0) -> Item:
    urls = {}
    for band, data in values.items():
        path = folder / f"{name}_{band}.tif"
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            width=grid.width,
            height=grid.height,
            count=1,
            dtype="uint16",
            crs=grid.crs,
            transform=grid.transform,
            nodata=0,
        ) as out:
            out.write(data.astype(np.uint16), 1)
        urls[band] = str(path)
    return Item(name, urls, offset)


def flat(grid, number: int, scene_class: int = 4) -> dict[str, np.ndarray]:
    shape = (grid.height, grid.width)
    return {b: np.full(shape, number) for b in OPTICAL} | {"SCL": np.full(shape, scene_class)}


def test_clouds_and_missing_pixels_are_not_clear(tmp_path):
    grid = grid_for(AREA)
    values = flat(grid, 2000)
    values["SCL"][:10] = 9
    values["B11"][-10:] = 0
    scene = read_scene(
        Acquisition(date(2026, 1, 1), 0, (write_item(tmp_path, grid, "a", values),)), grid
    )
    assert not scene.clear[:10].any()
    assert not scene.clear[-10:].any()
    assert scene.clear[10:-10].all()
    assert scene.image[0, 50, 50] == pytest.approx(0.2)


def test_second_tile_fills_the_gap_and_offset_is_applied(tmp_path):
    grid = grid_for(AREA)
    partial = flat(grid, 3000)
    for band in partial.values():
        band[:, :100] = 0
    items = (
        write_item(tmp_path, grid, "a", partial),
        write_item(tmp_path, grid, "b", flat(grid, 2500), offset=-1000),
    )
    scene = read_scene(Acquisition(date(2026, 1, 1), 0, items), grid)
    assert scene.clear.all()
    assert scene.image[2, 5, 20] == pytest.approx(0.15)
    assert scene.image[2, 5, 150] == pytest.approx(0.3)


def test_tiles_that_add_nothing_are_not_read(tmp_path):
    grid = grid_for(AREA)
    full = write_item(tmp_path, grid, "a", flat(grid, 3000))
    unreadable = Item("b", {band: "missing.tif" for band in full.urls}, 0.0)
    scene = read_scene(Acquisition(date(2026, 1, 1), 0, (full, unreadable)), grid)
    assert scene.clear.all()


def test_cut_transfers_are_retried(monkeypatch):
    calls = []

    def flaky(url, *_):
        calls.append(url)
        if len(calls) < 3:
            raise RasterioIOError("Read failed")
        return "pixels"

    monkeypatch.setattr("vision.scene.read_band", flaky)
    assert read_with_retry("https://x.test/B02.tif", None, None, pause=0) == "pixels"
    calls.clear()
    with pytest.raises(RasterioIOError):
        read_with_retry("https://x.test/B02.tif", None, None, attempts=2, pause=0)


def test_preview_bounds_surround_the_area(tmp_path):
    grid = grid_for(AREA)
    item = write_item(tmp_path, grid, "a", flat(grid, 1500))
    scene = read_scene(Acquisition(date(2026, 1, 1), 0, (item,)), grid)
    data, bounds = preview_jpeg(scene, grid, longest=100)
    with MemoryFile(data) as memory, memory.open() as image:
        assert max(image.width, image.height) == 100
    assert box(*bounds).buffer(1e-6).contains(AREA)
    np.testing.assert_allclose(bounds, AREA.bounds, atol=1e-3)
