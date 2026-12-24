CREATE TABLE imagery_analyses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    aoi_geojson JSONB NOT NULL,
    date_from DATE NOT NULL,
    date_to DATE NOT NULL,
    max_scenes INTEGER NOT NULL,
    max_cloud DOUBLE PRECISION NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    progress DOUBLE PRECISION NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    model_version TEXT,
    unreadable_dates DATE[] NOT NULL DEFAULT '{}',
    heartbeat_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);

CREATE TABLE imagery_scenes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_id UUID NOT NULL REFERENCES imagery_analyses(id) ON DELETE CASCADE,
    acquired_on DATE NOT NULL,
    item_ids TEXT[] NOT NULL,
    clear_fraction DOUBLE PRECISION NOT NULL,
    water_km2 DOUBLE PRECISION NOT NULL,
    total_water_km2 DOUBLE PRECISION NOT NULL,
    new_water_km2 DOUBLE PRECISION NOT NULL,
    unusual BOOLEAN NOT NULL DEFAULT FALSE,
    water_geojson JSONB NOT NULL,
    new_water_geojson JSONB NOT NULL,
    preview_jpeg BYTEA NOT NULL,
    preview_bounds DOUBLE PRECISION[] NOT NULL,
    UNIQUE (analysis_id, acquired_on)
);

CREATE INDEX idx_analyses_open ON imagery_analyses(created_at) WHERE status IN ('queued', 'running');
