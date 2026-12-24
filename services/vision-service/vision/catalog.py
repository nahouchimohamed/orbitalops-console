"""Find Sentinel-2 acquisitions in the public Earth Search catalogue."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

import httpx
from shapely.geometry import mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

SEARCH_URL = "https://earth-search.aws.element84.com/v1/search"
COLLECTION = "sentinel-2-l2a"
ASSETS = {
    "B02": "blue",
    "B03": "green",
    "B04": "red",
    "B08": "nir",
    "B11": "swir16",
    "B12": "swir22",
    "SCL": "scl",
}
FIELDS = [
    "id",
    "geometry",
    "properties.datetime",
    "properties.created",
    "properties.eo:cloud_cover",
    "properties.s2:processing_baseline",
    "properties.earthsearch:boa_offset_applied",
    *(f"assets.{name}.href" for name in ASSETS.values()),
]


@dataclass(frozen=True)
class Item:
    id: str
    urls: dict[str, str]
    offset: float  # digital numbers to add before scaling to reflectance


@dataclass(frozen=True)
class Acquisition:
    """All tiles seen over the area on one day."""

    day: date
    cloud_cover: float
    items: tuple[Item, ...]


def parse_item(feature: dict) -> Item:
    properties = feature["properties"]
    baseline = float(properties.get("s2:processing_baseline", 0) or 0)
    shifted = baseline >= 4 and not properties.get("earthsearch:boa_offset_applied", False)
    urls = {band: feature["assets"][asset]["href"] for band, asset in ASSETS.items()}
    return Item(feature["id"], urls, -1000.0 if shifted else 0.0)


def group_by_day(features: list[dict], area: BaseGeometry, coverage: float) -> list[Acquisition]:
    """Merge tiles from the same day and keep days that cover enough of the area."""
    days: dict[date, list[dict]] = defaultdict(list)
    for feature in features:
        days[date.fromisoformat(feature["properties"]["datetime"][:10])].append(feature)

    acquisitions = []
    for day, group in sorted(days.items()):
        footprint = unary_union([shape(f["geometry"]) for f in group])
        if footprint.intersection(area).area < coverage * area.area:
            continue
        # Tiles that cover most of the area come first, so fewer of them have to be read.
        # Among copies of the same tile the newest processing wins.
        group.sort(key=lambda f: f["properties"].get("created", ""), reverse=True)
        group.sort(key=lambda f: -round(shape(f["geometry"]).intersection(area).area, 6))
        cloud = sum(f["properties"]["eo:cloud_cover"] for f in group) / len(group)
        acquisitions.append(Acquisition(day, cloud, tuple(parse_item(f) for f in group)))
    return acquisitions


def spread(acquisitions: list[Acquisition], start: date, end: date, limit: int):
    """Split the period into equal slots and keep the clearest day of each."""
    if len(acquisitions) <= limit:
        return acquisitions
    span = (end - start).days + 1
    slots: dict[int, Acquisition] = {}
    for candidate in acquisitions:
        slot = (candidate.day - start).days * limit // span
        if slot not in slots or candidate.cloud_cover < slots[slot].cloud_cover:
            slots[slot] = candidate
    return [slots[slot] for slot in sorted(slots)]


class Catalog:
    def __init__(self, url: str = SEARCH_URL, client: httpx.Client | None = None):
        self.url = url
        self.client = client or httpx.Client(timeout=30, transport=httpx.HTTPTransport(retries=3))

    def search(
        self,
        area: BaseGeometry,
        start: date,
        end: date,
        limit: int,
        max_cloud: float,
        coverage: float = 0.95,
    ) -> list[Acquisition]:
        body = {
            "collections": [COLLECTION],
            "intersects": mapping(area),
            "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z",
            "query": {"eo:cloud_cover": {"lte": max_cloud}},
            "fields": {"include": FIELDS, "exclude": ["links"]},
            "limit": 100,
        }
        features: list[dict] = []
        url = self.url
        while True:
            response = self.client.post(url, json=body)
            response.raise_for_status()
            page = response.json()
            features += page["features"]
            following = next((x for x in page.get("links", []) if x["rel"] == "next"), None)
            if not following or not page["features"]:
                break
            url, body = following["href"], following.get("body", body)
        return spread(group_by_day(features, area, coverage), start, end, limit)
