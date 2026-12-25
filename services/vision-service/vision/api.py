"""REST API for water analyses."""

import logging
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_settings import BaseSettings
from pyproj import Geod
from shapely.errors import ShapelyError
from shapely.geometry import shape

from vision.catalog import SEARCH_URL, Catalog
from vision.inference import DEFAULT_MODEL, WaterModel
from vision.pipeline import Pipeline
from vision.store import Store
from vision.worker import Worker

logger = logging.getLogger(__name__)

NO_MODEL = "No water model is installed. Train and export one, or set MODEL_PATH"
MAX_AREA_KM2 = 2_500
MAX_DAYS = 731
FIRST_IMAGE = date(2015, 6, 27)


class Settings(BaseSettings):
    database_url: str = "postgres://orbital:orbital@localhost:5432/orbitalops?sslmode=disable"
    stac_url: str = SEARCH_URL
    model_path: Path = DEFAULT_MODEL
    inference_threads: int = 0


class AnalysisRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    aoi_geojson: dict
    date_from: date
    date_to: date
    max_scenes: int = Field(default=8, ge=1, le=16)
    max_cloud: float = Field(default=40, ge=0, le=100)

    @field_validator("aoi_geojson")
    @classmethod
    def check_area(cls, value: dict) -> dict:
        if value.get("type") not in ("Polygon", "MultiPolygon"):
            raise ValueError("the area must be a GeoJSON Polygon or MultiPolygon")
        try:
            area = shape(value)
            valid = not area.is_empty and area.is_valid
        except (ShapelyError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            valid = False
        if not valid:
            raise ValueError("the area is not a valid polygon")
        west, south, east, north = area.bounds
        if west < -180 or east > 180 or south < -80 or north > 84:
            raise ValueError("the area is outside Sentinel-2 coverage")
        # The bounding box is what gets downloaded and processed.
        size = Geod(ellps="WGS84").geometry_area_perimeter(area.envelope)[0]
        if abs(size) / 1e6 > MAX_AREA_KM2:
            raise ValueError(f"the area is larger than {MAX_AREA_KM2} km²")
        if abs(size) / 1e6 < 0.01:
            raise ValueError("the area is smaller than one hectare")
        return value

    @model_validator(mode="after")
    def check_period(self) -> "AnalysisRequest":
        if self.date_to < self.date_from:
            raise ValueError("the end date is before the start date")
        if self.date_from < FIRST_IMAGE:
            raise ValueError(f"Sentinel-2 images start on {FIRST_IMAGE}")
        if (self.date_to - self.date_from).days > MAX_DAYS:
            raise ValueError("the period is longer than two years")
        return self


def create_app(store: Store, worker: Worker | None, model_info: dict | None) -> FastAPI:
    """Without a model the service still serves old results, but accepts no new analyses."""

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        store.open()
        if worker:
            worker.start()
        yield
        if worker:
            worker.stop()
        store.close()

    app = FastAPI(title="vision-service", lifespan=lifespan)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok", "service": "vision-service"}

    @app.get("/readyz")
    def readyz(response: Response) -> dict:
        try:
            store.ping()
        except Exception:
            response.status_code = 503
            return {"status": "not_ready"}
        return {"status": "ready"}

    @app.get("/api/v1/water-model")
    def model() -> dict:
        if model_info is None:
            raise HTTPException(503, NO_MODEL)
        return model_info

    @app.post("/api/v1/analyses", status_code=202)
    def create(request: AnalysisRequest) -> dict:
        if model_info is None:
            raise HTTPException(503, NO_MODEL)
        return store.create(request.model_dump())

    @app.get("/api/v1/analyses")
    def list_analyses() -> list[dict]:
        return store.recent()

    @app.get("/api/v1/analyses/{analysis_id}")
    def get_analysis(analysis_id: UUID) -> dict:
        analysis = store.get(analysis_id)
        if analysis is None:
            raise HTTPException(404, "analysis not found")
        return analysis

    @app.get("/api/v1/analyses/{analysis_id}/scenes/{scene_id}/layers")
    def layers(analysis_id: UUID, scene_id: UUID) -> dict:
        found = store.layers(analysis_id, scene_id)
        if found is None:
            raise HTTPException(404, "scene not found")
        return found

    @app.get("/api/v1/analyses/{analysis_id}/scenes/{scene_id}/preview.jpg")
    def preview(analysis_id: UUID, scene_id: UUID) -> Response:
        image = store.preview(analysis_id, scene_id)
        if image is None:
            raise HTTPException(404, "scene not found")
        return Response(
            image, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"}
        )

    return app


def build() -> FastAPI:
    """Entry point for uvicorn --factory."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings()
    store = Store(settings.database_url)
    if not settings.model_path.exists():
        logger.warning("%s (looked for %s)", NO_MODEL, settings.model_path)
        return create_app(store, None, None)
    model = WaterModel(settings.model_path, settings.inference_threads)
    worker = Worker(store, Pipeline(Catalog(settings.stac_url), model))
    return create_app(store, worker, model.info)
