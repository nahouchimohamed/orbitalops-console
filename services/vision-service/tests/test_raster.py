import numpy as np
import pytest
from affine import Affine
from pyproj import Geod
from shapely.geometry import box, shape

from vision.raster import (
    Grid,
    drop_specks,
    grid_for,
    mask_to_features,
    predict_tiled,
    tile_starts,
    utm_crs,
)

JAKARTA = box(106.80, -6.12, 106.82, -6.10)


@pytest.mark.parametrize(
    ("longitude", "latitude", "epsg"),
    [(106.8, -6.2, 32748), (139.7, 35.6, 32654), (-180, 10, 32601), (180, 10, 32660)],
)
def test_utm_zone(longitude, latitude, epsg):
    assert utm_crs(longitude, latitude).to_epsg() == epsg


def test_grid_covers_the_area_on_whole_pixels():
    grid = grid_for(JAKARTA)
    assert grid.transform.c % 10 == 0
    assert grid.transform.f % 10 == 0
    true_km2 = Geod(ellps="WGS84").geometry_area_perimeter(JAKARTA)[0] / 1e6
    assert grid.inside(JAKARTA).sum() * grid.pixel_km2 == pytest.approx(true_km2, rel=0.005)


@pytest.mark.parametrize("length", [100, 512, 513, 960, 1500, 3070])
def test_tiles_cover_every_pixel(length):
    covered = np.zeros(max(length, 512), dtype=int)
    for start in tile_starts(length, 512, 64):
        assert start >= 0
        assert start + 512 <= len(covered)
        covered[start : start + 512] += 1
    assert covered.min() >= 1


@pytest.mark.parametrize("size", [(40, 300), (64, 64), (150, 97)])
def test_tiled_prediction_matches_a_direct_one(size):
    image = np.random.default_rng(0).random((2, *size), dtype=np.float32)
    result = predict_tiled(image, lambda tile: tile[0] + tile[1], tile=64, overlap=16)
    assert result.shape == size
    np.testing.assert_allclose(result, image.sum(axis=0), rtol=1e-5)


def test_specks_are_removed_without_filling_holes():
    mask = np.zeros((40, 40), dtype=bool)
    mask[5:25, 5:25] = True
    mask[10, 10] = False
    mask[35, 35] = True
    cleaned = drop_specks(mask, 20)
    assert not cleaned[35, 35]
    assert not cleaned[10, 10]
    assert cleaned.sum() == 399


def test_polygons_land_in_the_right_place_with_the_right_area():
    grid = grid_for(JAKARTA)
    mask = np.zeros((grid.height, grid.width), dtype=bool)
    mask[20:70, 30:130] = True  # 500 m by 1000 m
    features = mask_to_features(mask, grid)["features"]
    assert len(features) == 1
    assert features[0]["properties"]["area_km2"] == pytest.approx(0.5)
    polygon = shape(features[0]["geometry"])
    assert JAKARTA.buffer(1e-4).contains(polygon)
    geodesic = abs(Geod(ellps="WGS84").geometry_area_perimeter(polygon)[0]) / 1e6
    assert geodesic == pytest.approx(0.5, rel=0.01)


def test_empty_mask_gives_no_features():
    grid = Grid(utm_crs(0, 0), Affine(10, 0, 0, 0, -10, 0), 10, 10)
    assert mask_to_features(np.zeros((10, 10), dtype=bool), grid)["features"] == []
