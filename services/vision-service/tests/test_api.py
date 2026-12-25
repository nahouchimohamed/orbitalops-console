from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from vision.api import build, create_app


class MemoryStore:
    def __init__(self):
        self.rows = {}
        self.online = True

    def open(self): ...

    def close(self): ...

    def ping(self):
        if not self.online:
            raise ConnectionError

    def create(self, request):
        row = {"id": str(uuid4()), "status": "queued", **request}
        self.rows[row["id"]] = row
        return row

    def recent(self):
        return list(self.rows.values())

    def get(self, analysis_id):
        return self.rows.get(str(analysis_id))

    def layers(self, *_):
        return None

    def preview(self, *_):
        return b"jpeg"


@pytest.fixture
def store():
    return MemoryStore()


@pytest.fixture
def client(store):
    with TestClient(create_app(store, None, {"version": "fake-1"})) as client:
        yield client


@pytest.fixture
def body(aoi):
    return {
        "name": "Jakarta",
        "aoi_geojson": aoi,
        "date_from": "2026-01-01",
        "date_to": "2026-06-30",
    }


def test_create_then_read(client, body):
    created = client.post("/api/v1/analyses", json=body)
    assert created.status_code == 202
    assert created.json()["max_scenes"] == 8
    found = client.get(f"/api/v1/analyses/{created.json()['id']}")
    assert found.json()["name"] == "Jakarta"
    assert len(client.get("/api/v1/analyses").json()) == 1


def square(west, south, size):
    east, north = west + size, south + size
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return {"type": "Polygon", "coordinates": [ring]}


@pytest.mark.parametrize(
    "change",
    [
        {"date_from": "2026-07-01"},
        {"date_from": "2014-01-01"},
        {"date_from": "2023-01-01"},
        {"max_scenes": 0},
        {"name": ""},
        {"aoi_geojson": {"type": "Point", "coordinates": [1, 2]}},
        {"aoi_geojson": {"type": "Polygon", "coordinates": []}},
        {"aoi_geojson": {"type": "Polygon", "coordinates": [[[0, 0], [1, 1]]]}},
        {"aoi_geojson": {"type": "Polygon"}},
        {"aoi_geojson": square(10, 10, 2)},
        {"aoi_geojson": square(10, 85, 0.1)},
        {"aoi_geojson": square(10, 10, 0.0001)},
    ],
)
def test_bad_requests_are_rejected(client, body, change):
    assert client.post("/api/v1/analyses", json=body | change).status_code == 422


def test_unknown_ids_give_404(client):
    analysis = f"/api/v1/analyses/{uuid4()}"
    assert client.get(analysis).status_code == 404
    assert client.get(f"{analysis}/scenes/{uuid4()}/layers").status_code == 404


def test_preview_is_a_jpeg(client):
    image = client.get(f"/api/v1/analyses/{uuid4()}/scenes/{uuid4()}/preview.jpg")
    assert image.headers["content-type"] == "image/jpeg"


def test_readiness_follows_the_database(client, store):
    assert client.get("/readyz").status_code == 200
    store.online = False
    assert client.get("/readyz").status_code == 503


def test_without_a_model_old_results_stay_readable(store, body, monkeypatch, tmp_path):
    monkeypatch.setenv("MODEL_PATH", str(tmp_path / "missing.onnx"))
    monkeypatch.setattr("vision.api.Store", lambda _: store)
    with TestClient(build()) as client:
        assert client.get("/readyz").status_code == 200
        assert client.get("/api/v1/analyses").json() == []
        refused = client.post("/api/v1/analyses", json=body)
        assert refused.status_code == 503
        assert "No water model" in refused.json()["detail"]
