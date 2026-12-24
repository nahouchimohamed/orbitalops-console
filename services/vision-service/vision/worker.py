"""Background worker that runs queued analyses one at a time."""

import logging
import threading
from contextlib import contextmanager
from uuid import UUID

from vision.pipeline import NoImagery, Pipeline
from vision.store import Store

logger = logging.getLogger(__name__)


class Worker:
    def __init__(
        self,
        store: Store,
        pipeline: Pipeline,
        idle_seconds: float = 2.0,
        heartbeat_seconds: float = 30.0,
    ):
        self.store = store
        self.pipeline = pipeline
        self.idle_seconds = idle_seconds
        self.heartbeat_seconds = heartbeat_seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="analysis-worker", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                busy = self.run_once()
            except Exception:
                logger.exception("worker could not reach the job queue")
                busy = False
            if not busy:
                self._stop.wait(self.idle_seconds)

    @contextmanager
    def _heartbeat(self, analysis_id: UUID):
        """Show that the job is alive even while one scene takes minutes to download."""
        done = threading.Event()

        def beat() -> None:
            while not done.wait(self.heartbeat_seconds):
                try:
                    self.store.heartbeat(analysis_id)
                except Exception:
                    logger.warning("heartbeat for %s failed", analysis_id)

        thread = threading.Thread(target=beat, name="heartbeat", daemon=True)
        thread.start()
        try:
            yield
        finally:
            done.set()
            thread.join()

    def run_once(self) -> bool:
        """Run one job. Returns False when the queue is empty."""
        job = self.store.claim()
        if job is None:
            return False
        logger.info("analysis %s started", job["id"])
        try:
            with self._heartbeat(job["id"]):
                result = self.pipeline.run(
                    job["aoi_geojson"],
                    job["date_from"],
                    job["date_to"],
                    job["max_scenes"],
                    job["max_cloud"],
                    on_progress=lambda value: self.store.progress(job["id"], value),
                )
            self.store.finish(job["id"], self.pipeline.model.info["version"], result)
            logger.info("analysis %s finished with %d scenes", job["id"], len(result.scenes))
        except NoImagery as reason:
            self.store.fail(job["id"], str(reason))
        except Exception:
            logger.exception("analysis %s failed", job["id"])
            self.store.fail(job["id"], "Processing failed, see the vision-service log")
        return True
