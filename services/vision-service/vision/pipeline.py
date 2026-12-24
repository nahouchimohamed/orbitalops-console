"""Turn an area and a period into dated water maps."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import numpy as np
from rasterio.errors import RasterioIOError
from shapely.geometry import shape

from vision.catalog import Acquisition, Catalog
from vision.inference import WaterModel
from vision.raster import drop_specks, grid_for, mask_to_features
from vision.scene import Scene, preview_jpeg, read_scene
from vision.timeseries import DayStats, new_water, summarize

logger = logging.getLogger(__name__)

# Days where cloud hides more than this share of the area are dropped.
MIN_CLEAR = 0.4
# Smallest patch kept, in 10 m pixels: 20 pixels is 0.2 hectares.
MIN_PATCH = 20


class NoImagery(Exception):
    """No usable acquisition for the request."""


@dataclass
class SceneResult:
    day: date
    item_ids: list[str]
    stats: DayStats
    water: dict
    new_water: dict
    preview: bytes
    bounds: list[float]


@dataclass
class Result:
    scenes: list[SceneResult]
    unreadable: list[date]  # days whose files could not be downloaded


class Pipeline:
    def __init__(
        self,
        catalog: Catalog,
        model: WaterModel,
        reader: Callable[..., Scene] = read_scene,
    ):
        self.catalog = catalog
        self.model = model
        self.reader = reader

    def run(
        self,
        aoi: dict,
        start: date,
        end: date,
        max_scenes: int,
        max_cloud: float,
        on_progress: Callable[[float], None] = lambda _: None,
    ) -> Result:
        area = shape(aoi)
        found = self.catalog.search(area, start, end, max_scenes, max_cloud)
        if not found:
            raise NoImagery("No Sentinel-2 images cover this area in the selected period")

        grid = grid_for(area)
        inside = grid.inside(area)
        kept: list[tuple[Acquisition, bytes, list[float]]] = []
        water_days, clear_days, unreadable = [], [], []
        for step, acquisition in enumerate(found, start=1):
            try:
                scene = self.reader(acquisition, grid)
            except RasterioIOError:
                logger.exception("skipping %s, its files cannot be read", acquisition.day)
                unreadable.append(acquisition.day)
                continue
            clear = scene.clear & inside
            share = clear.sum() / inside.sum()
            logger.info("scene %s is %.0f%% clear", acquisition.day, share * 100)
            if share >= MIN_CLEAR:
                water = self.model.water_mask(scene.image) & clear
                water_days.append(drop_specks(water, MIN_PATCH))
                clear_days.append(clear)
                kept.append((acquisition, *preview_jpeg(scene, grid)))
            on_progress(0.9 * step / len(found))
        if len(unreadable) == len(found):
            raise NoImagery("The satellite images could not be downloaded, try again later")
        if not kept:
            raise NoImagery("Clouds hide this area in every image of the selected period")

        water, clear = np.stack(water_days), np.stack(clear_days)
        fresh = np.stack([drop_specks(day, MIN_PATCH) for day in new_water(water, clear)])
        stats = summarize(water, clear, inside, fresh, grid.pixel_km2)
        scenes = [
            SceneResult(
                day=acquisition.day,
                item_ids=[item.id for item in acquisition.items],
                stats=stats[i],
                water=mask_to_features(water[i], grid),
                new_water=mask_to_features(fresh[i], grid),
                preview=preview,
                bounds=bounds,
            )
            for i, (acquisition, preview, bounds) in enumerate(kept)
        ]
        return Result(scenes, unreadable)
