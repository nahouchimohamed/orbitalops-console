from datetime import date

import numpy as np
import pytest
from conftest import FakeCatalog, FakeModel, make_scene
from rasterio.errors import RasterioIOError

from vision.pipeline import NoImagery, Pipeline
from vision.timeseries import flag_unusual, summarize, usual_water

DAYS = [date(2026, month, 1) for month in range(1, 7)]
PERIOD = (date(2026, 1, 1), date(2026, 6, 30), 8, 40)


def test_flood_day_is_flagged_and_mapped(aoi):
    flooded = DAYS[3]

    def reader(acquisition, grid):
        return make_scene(grid, 0.5 if acquisition.day == flooded else 0.2)

    seen = []
    scenes = Pipeline(FakeCatalog(DAYS), FakeModel(), reader).run(aoi, *PERIOD, seen.append).scenes
    assert [s.day for s in scenes if s.stats.unusual] == [flooded]
    flood = scenes[3]
    assert flood.stats.new_water_km2 == pytest.approx(flood.stats.water_km2 * 0.6, rel=0.02)
    assert len(flood.new_water["features"]) == 1
    assert scenes[0].new_water["features"] == []
    assert seen == sorted(seen)


def test_cloudy_days_are_dropped(aoi):
    def reader(acquisition, grid):
        return make_scene(grid, 0.2, cloud_rows=0.9 if acquisition.day == DAYS[0] else 0)

    scenes = Pipeline(FakeCatalog(DAYS), FakeModel(), reader).run(aoi, *PERIOD).scenes
    assert [s.day for s in scenes] == DAYS[1:]


@pytest.mark.parametrize("days", [[], DAYS])
def test_no_usable_imagery_is_reported(aoi, days):
    def reader(_, grid):
        return make_scene(grid, 0.2, cloud_rows=1.0)

    with pytest.raises(NoImagery):
        Pipeline(FakeCatalog(days), FakeModel(), reader).run(aoi, *PERIOD)


def test_an_unreadable_day_is_skipped_and_reported(aoi):
    broken = {DAYS[1]}

    def reader(acquisition, grid):
        if acquisition.day in broken:
            raise RasterioIOError("no connection")
        return make_scene(grid, 0.2)

    pipeline = Pipeline(FakeCatalog(DAYS), FakeModel(), reader)
    result = pipeline.run(aoi, *PERIOD)
    assert result.unreadable == [DAYS[1]]
    assert len(result.scenes) == len(DAYS) - 1
    broken.update(DAYS)
    with pytest.raises(NoImagery, match="could not be downloaded"):
        pipeline.run(aoi, *PERIOD)


def test_clouds_do_not_look_like_a_drought():
    water = np.zeros((4, 10, 10), dtype=bool)
    water[:, :5] = True
    clear = np.ones_like(water)
    clear[3, :5] = False
    water &= clear
    inside = np.ones((10, 10), dtype=bool)
    days = summarize(water, clear, inside, np.zeros_like(water), 1.0)
    assert days[3].water_km2 == 0
    assert [d.total_water_km2 for d in days] == [50, 50, 50, 50]


def test_never_seen_pixels_are_not_usual_water():
    usual, known = usual_water(np.zeros((3, 2, 2), dtype=bool), np.zeros((3, 2, 2), dtype=bool))
    assert not usual.any()
    assert not known.any()


def test_small_wobbles_and_short_series_are_not_flagged():
    assert not flag_unusual(np.array([10, 10, 10, 10, 10, 10.2])).any()
    assert not flag_unusual(np.array([10, 10, 30])).any()
    assert flag_unusual(np.array([10, 10.1, 9.9, 10, 10.1, 14])).tolist() == [False] * 5 + [True]
