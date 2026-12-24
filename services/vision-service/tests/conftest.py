from datetime import date

import numpy as np
import pytest

from vision.catalog import Acquisition, Item
from vision.scene import Scene


class FakeCatalog:
    def __init__(self, days: list[date]):
        self.days = days

    def search(self, *_args, **_kwargs):
        return [Acquisition(day, 5.0, (Item(f"S2_{day}", {}, 0.0),)) for day in self.days]


class FakeModel:
    """Calls a pixel water when its near infrared reflectance is low."""

    info = {"version": "fake-1", "bands": []}

    def water_mask(self, image: np.ndarray) -> np.ndarray:
        return image[3] < 0.1


def make_scene(grid, water_columns: float, cloud_rows: float = 0.0) -> Scene:
    image = np.full((6, grid.height, grid.width), 0.3, dtype=np.float32)
    image[:, :, : int(grid.width * water_columns)] = 0.02
    clear = np.ones((grid.height, grid.width), dtype=bool)
    clear[: int(grid.height * cloud_rows)] = False
    return Scene(image, clear)


@pytest.fixture
def aoi() -> dict:
    ring = [[106.80, -6.12], [106.82, -6.12], [106.82, -6.10], [106.80, -6.10], [106.80, -6.12]]
    return {"type": "Polygon", "coordinates": [ring]}
