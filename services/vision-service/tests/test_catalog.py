import json
from datetime import date

import httpx
from shapely.geometry import box, mapping

from vision.catalog import ASSETS, Acquisition, Catalog, group_by_day, parse_item, spread

AREA = box(106.7, -6.35, 106.95, -6.1)


def feature(day: str, cloud: float = 10, footprint=AREA, **properties) -> dict:
    return {
        "id": f"S2_{day}",
        "geometry": mapping(footprint),
        "properties": {"datetime": f"{day}T03:19:41Z", "eo:cloud_cover": cloud, **properties},
        "assets": {name: {"href": f"https://example.test/{name}.tif"} for name in ASSETS.values()},
    }


def test_offset_only_applies_to_uncorrected_new_baselines():
    def offset(**properties):
        return parse_item(feature("2026-01-01", **properties)).offset

    applied = {"earthsearch:boa_offset_applied": True}
    assert offset(**{"s2:processing_baseline": "05.09"}) == -1000
    assert offset(**{"s2:processing_baseline": "05.09"}, **applied) == 0
    assert offset(**{"s2:processing_baseline": "03.01"}) == 0


def test_days_that_miss_most_of_the_area_are_dropped():
    west, east = box(106.7, -6.35, 106.8, -6.1), box(106.8, -6.35, 106.95, -6.1)
    features = [
        feature("2026-01-01", footprint=west),
        feature("2026-01-06", footprint=west),
        feature("2026-01-06", footprint=east),
    ]
    days = group_by_day(features, AREA, 0.95)
    assert [d.day for d in days] == [date(2026, 1, 6)]
    assert len(days[0].items) == 2


def test_spread_keeps_the_clearest_day_per_slot():
    days = [Acquisition(date(2026, 1, d), c, ()) for d, c in [(1, 30), (4, 5), (20, 9), (30, 2)]]
    kept = spread(days, date(2026, 1, 1), date(2026, 1, 31), 2)
    assert [d.day.day for d in kept] == [4, 30]


def test_search_follows_pages():
    bodies = []

    def respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        if "token" in body:
            return httpx.Response(200, json={"features": [feature("2026-02-01")], "links": []})
        link = {"rel": "next", "href": "https://example.test/search", "body": {"token": "b"}}
        return httpx.Response(200, json={"features": [feature("2026-01-01")], "links": [link]})

    client = httpx.Client(transport=httpx.MockTransport(respond))
    catalog = Catalog("https://example.test/search", client)
    found = catalog.search(AREA, date(2026, 1, 1), date(2026, 3, 1), 8, 40)
    assert [a.day for a in found] == [date(2026, 1, 1), date(2026, 2, 1)]
    assert bodies[0]["query"] == {"eo:cloud_cover": {"lte": 40}}
