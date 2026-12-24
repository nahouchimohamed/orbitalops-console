"""Queue behaviour against a real Postgres. Set TEST_DATABASE_URL to run these."""

import os
import time
from datetime import date
from pathlib import Path

import psycopg
import pytest
from conftest import FakeModel

from vision.pipeline import NoImagery, Result, SceneResult
from vision.store import Store
from vision.timeseries import DayStats
from vision.worker import Worker

URL = os.environ.get("TEST_DATABASE_URL")
MIGRATIONS = Path(__file__).parents[3] / "migrations"
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


@pytest.fixture
def store():
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute((MIGRATIONS / "000003_imagery.down.sql").read_text())
        conn.execute((MIGRATIONS / "000003_imagery.up.sql").read_text())
    store = Store(URL)
    store.open()
    yield store
    store.close()


@pytest.fixture
def request_row(aoi):
    return {
        "name": "Jakarta",
        "aoi_geojson": aoi,
        "date_from": date(2026, 1, 1),
        "date_to": date(2026, 6, 30),
        "max_scenes": 8,
        "max_cloud": 40.0,
    }


class StubPipeline:
    model = FakeModel()

    def __init__(self, outcome):
        self.outcome = outcome

    def run(self, *_args, on_progress):
        on_progress(0.5)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def scene() -> SceneResult:
    empty = {"type": "FeatureCollection", "features": []}
    stats = DayStats(0.9, 1.5, 1.6, 0.2, unusual=True)
    return SceneResult(date(2026, 1, 5), ["S2_a"], stats, empty, empty, b"jpeg", [1, 2, 3, 4])


def test_worker_saves_a_finished_analysis(store, request_row):
    created = store.create(request_row)
    worker = Worker(store, StubPipeline(Result([scene()], [date(2026, 2, 1)])))
    assert worker.run_once()
    assert not worker.run_once()
    saved = store.get(created["id"])
    assert (saved["status"], saved["progress"], saved["model_version"]) == (
        "succeeded",
        1,
        "fake-1",
    )
    assert saved["unreadable_dates"] == [date(2026, 2, 1)]
    (row,) = saved["scenes"]
    assert row["total_water_km2"] == 1.6
    assert row["unusual"]
    assert store.preview(created["id"], row["id"]) == b"jpeg"
    assert store.layers(created["id"], row["id"])["water"]["features"] == []


@pytest.mark.parametrize(
    ("outcome", "message"),
    [(NoImagery("too cloudy"), "too cloudy"), (RuntimeError("secret"), "Processing failed")],
)
def test_failures_are_recorded_without_leaking_details(store, request_row, outcome, message):
    created = store.create(request_row)
    Worker(store, StubPipeline(outcome)).run_once()
    saved = store.get(created["id"])
    assert saved["status"] == "failed"
    assert saved["error"].startswith(message)


def test_two_workers_never_share_a_job(store, request_row):
    first, second = store.create(request_row), store.create(request_row)
    claimed = {store.claim()["id"], store.claim()["id"]}
    assert claimed == {first["id"], second["id"]}
    assert store.claim() is None


def test_crashed_jobs_are_retried_then_given_up(store, request_row):
    created = store.create(request_row)

    def go_stale():
        with store.pool.connection() as conn:
            conn.execute("UPDATE imagery_analyses SET heartbeat_at = NOW() - INTERVAL '1 hour'")

    for _ in range(3):
        assert store.claim()["id"] == created["id"]
        assert store.claim() is None
        go_stale()
    assert store.claim() is None
    assert store.get(created["id"])["status"] == "failed"


def test_a_slow_job_keeps_its_claim(store, request_row):
    store.create(request_row)
    stolen = []

    class SlowPipeline(StubPipeline):
        def run(self, *_args, on_progress):
            with store.pool.connection() as conn:
                conn.execute("UPDATE imagery_analyses SET heartbeat_at = NOW() - INTERVAL '1 hour'")
            time.sleep(0.5)
            stolen.append(store.claim())
            return self.outcome

    Worker(store, SlowPipeline(Result([scene()], [])), heartbeat_seconds=0.05).run_once()
    assert stolen == [None]
