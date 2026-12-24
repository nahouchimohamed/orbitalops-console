"""Analyses and their results in Postgres, which also serves as the job queue."""

from dataclasses import asdict
from uuid import UUID

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from vision.pipeline import Result

MAX_ATTEMPTS = 3
STALE_AFTER = "5 minutes"

ANALYSIS_COLUMNS = """id, name, aoi_geojson, date_from, date_to, max_scenes, max_cloud, status,
    progress, error, model_version, unreadable_dates, created_at, finished_at"""
SCENE_COLUMNS = """id, acquired_on, item_ids, clear_fraction, water_km2, total_water_km2,
    new_water_km2, unusual, preview_bounds"""

CLAIM = f"""
UPDATE imagery_analyses
SET status = 'running', attempts = attempts + 1, progress = 0, heartbeat_at = NOW()
WHERE id = (
    SELECT id FROM imagery_analyses
    WHERE status = 'queued'
       OR (status = 'running' AND heartbeat_at < NOW() - INTERVAL '{STALE_AFTER}'
           AND attempts < {MAX_ATTEMPTS})
    ORDER BY created_at
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
RETURNING {ANALYSIS_COLUMNS}"""


class Store:
    def __init__(self, url: str):
        self.pool = ConnectionPool(
            url, min_size=1, max_size=5, open=False, kwargs={"row_factory": dict_row}
        )

    def open(self) -> None:
        self.pool.open()

    def close(self) -> None:
        self.pool.close()

    def ping(self) -> None:
        with self.pool.connection(timeout=2) as conn:
            conn.execute("SELECT 1")

    def create(self, request: dict) -> dict:
        with self.pool.connection() as conn:
            return conn.execute(
                f"""INSERT INTO imagery_analyses
                    (name, aoi_geojson, date_from, date_to, max_scenes, max_cloud)
                VALUES (%(name)s, %(aoi)s, %(date_from)s, %(date_to)s, %(max_scenes)s,
                    %(max_cloud)s)
                RETURNING {ANALYSIS_COLUMNS}""",
                request | {"aoi": Jsonb(request["aoi_geojson"])},
            ).fetchone()

    def recent(self, limit: int = 50) -> list[dict]:
        with self.pool.connection() as conn:
            return conn.execute(
                f"SELECT {ANALYSIS_COLUMNS} FROM imagery_analyses "
                "ORDER BY created_at DESC LIMIT %s",
                (limit,),
            ).fetchall()

    def get(self, analysis_id: UUID) -> dict | None:
        with self.pool.connection() as conn:
            analysis = conn.execute(
                f"SELECT {ANALYSIS_COLUMNS} FROM imagery_analyses WHERE id = %s", (analysis_id,)
            ).fetchone()
            if analysis:
                analysis["scenes"] = conn.execute(
                    f"SELECT {SCENE_COLUMNS} FROM imagery_scenes "
                    "WHERE analysis_id = %s ORDER BY acquired_on",
                    (analysis_id,),
                ).fetchall()
            return analysis

    def layers(self, analysis_id: UUID, scene_id: UUID) -> dict | None:
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT water_geojson AS water, new_water_geojson AS new_water "
                "FROM imagery_scenes WHERE analysis_id = %s AND id = %s",
                (analysis_id, scene_id),
            ).fetchone()

    def preview(self, analysis_id: UUID, scene_id: UUID) -> bytes | None:
        with self.pool.connection() as conn:
            row = conn.execute(
                "SELECT preview_jpeg FROM imagery_scenes WHERE analysis_id = %s AND id = %s",
                (analysis_id, scene_id),
            ).fetchone()
            return bytes(row["preview_jpeg"]) if row else None

    def claim(self) -> dict | None:
        """Take the oldest open job. Safe with several workers, and recovers crashed ones."""
        with self.pool.connection() as conn:
            conn.execute(
                f"""UPDATE imagery_analyses
                SET status = 'failed', error = 'The worker stopped repeatedly',
                    finished_at = NOW()
                WHERE status = 'running' AND attempts >= {MAX_ATTEMPTS}
                  AND heartbeat_at < NOW() - INTERVAL '{STALE_AFTER}'"""
            )
            return conn.execute(CLAIM).fetchone()

    def progress(self, analysis_id: UUID, value: float) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE imagery_analyses SET progress = %s, heartbeat_at = NOW() WHERE id = %s",
                (value, analysis_id),
            )

    def heartbeat(self, analysis_id: UUID) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE imagery_analyses SET heartbeat_at = NOW() WHERE id = %s", (analysis_id,)
            )

    def fail(self, analysis_id: UUID, message: str) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE imagery_analyses SET status = 'failed', error = %s, finished_at = NOW() "
                "WHERE id = %s",
                (message, analysis_id),
            )

    def finish(self, analysis_id: UUID, model_version: str, result: Result) -> None:
        """Save every scene and close the job in one transaction."""
        with self.pool.connection() as conn:
            conn.execute("DELETE FROM imagery_scenes WHERE analysis_id = %s", (analysis_id,))
            for scene in result.scenes:
                conn.execute(
                    """INSERT INTO imagery_scenes
                        (analysis_id, acquired_on, item_ids, clear_fraction, water_km2,
                         total_water_km2, new_water_km2, unusual, water_geojson,
                         new_water_geojson, preview_jpeg, preview_bounds)
                    VALUES (%(analysis_id)s, %(day)s, %(item_ids)s, %(clear_fraction)s,
                        %(water_km2)s, %(total_water_km2)s, %(new_water_km2)s, %(unusual)s,
                        %(water)s, %(new_water)s, %(preview)s, %(bounds)s)""",
                    {
                        **asdict(scene.stats),
                        "analysis_id": analysis_id,
                        "day": scene.day,
                        "item_ids": scene.item_ids,
                        "water": Jsonb(scene.water),
                        "new_water": Jsonb(scene.new_water),
                        "preview": scene.preview,
                        "bounds": scene.bounds,
                    },
                )
            conn.execute(
                "UPDATE imagery_analyses SET status = 'succeeded', progress = 1, error = NULL, "
                "model_version = %s, unreadable_dates = %s, finished_at = NOW() WHERE id = %s",
                (model_version, result.unreadable, analysis_id),
            )
