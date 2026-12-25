const API_BASE = import.meta.env.VITE_API_BASE?.replace(/\/$/, "") || "";

/** Turn an error body from any of the services into one readable sentence. */
export function errorMessage(body: string, fallback: string): string {
  try {
    const parsed = JSON.parse(body) as { error?: string; detail?: string | Array<{ msg: string }> };
    if (Array.isArray(parsed.detail)) {
      return parsed.detail.map((d) => d.msg.replace(/^Value error, /, "")).join("; ") || fallback;
    }
    return parsed.detail ?? parsed.error ?? fallback;
  } catch {
    return body || fallback;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(errorMessage(text, res.statusText));
  }
  return res.json() as Promise<T>;
}

export type Satellite = {
  id: string;
  name: string;
  norad_id?: number;
  tle_line1: string;
  tle_line2: string;
};

export type GroundStation = {
  id: string;
  name: string;
  latitude: number;
  longitude: number;
  altitude_m: number;
  min_elevation_deg: number;
};

export type TrackSample = {
  time: string;
  latitude: number;
  longitude: number;
  altitude_km: number;
};

export type GroundTrack = {
  satellite_id: string;
  satellite_name: string;
  samples: TrackSample[];
};

export type PassWindow = {
  satellite_id: string;
  satellite_name: string;
  station_id: string;
  station_name: string;
  aos: string;
  los: string;
  max_elevation_deg: number;
  max_elevation_at: string;
  quality?: string;
};

export type ImagingPlan = {
  id: string;
  request_id: string;
  satellite_id: string;
  satellite_name?: string;
  start_time: string;
  end_time: string;
  look_side: string;
  status: string;
  command_sequence: Array<{ time: string; command: string; args?: Record<string, unknown> }>;
};

export type SystemStatus = {
  gateway: string;
  planning: boolean;
  vision?: boolean;
  orbit: string;
  time: string;
  planning_latency_ms?: number;
};

export type Analysis = {
  id: string;
  name: string;
  date_from: string;
  date_to: string;
  status: "queued" | "running" | "succeeded" | "failed";
  progress: number;
  error?: string | null;
  unreadable_dates?: string[];
  created_at: string;
};

export type ImageryScene = {
  id: string;
  acquired_on: string;
  clear_fraction: number;
  water_km2: number;
  total_water_km2: number;
  new_water_km2: number;
  unusual: boolean;
  preview_bounds: [number, number, number, number];
};

export type AnalysisDetail = Analysis & { scenes: ImageryScene[] };

export type AnalysisInput = {
  name: string;
  aoi_geojson: object;
  date_from: string;
  date_to: string;
  max_scenes: number;
};

export type FeatureCollection = {
  type: "FeatureCollection";
  features: Array<{ type: "Feature"; geometry: object; properties: { area_km2: number } }>;
};

export type WaterLayers = { water: FeatureCollection; new_water: FeatureCollection };

export const api = {
  analyses: () => request<Analysis[]>("/api/v1/analyses"),
  analysis: (id: string) => request<AnalysisDetail>(`/api/v1/analyses/${id}`),
  createAnalysis: (body: AnalysisInput) =>
    request<Analysis>("/api/v1/analyses", { method: "POST", body: JSON.stringify(body) }),
  waterLayers: (analysisId: string, sceneId: string) =>
    request<WaterLayers>(`/api/v1/analyses/${analysisId}/scenes/${sceneId}/layers`),
  previewUrl: (analysisId: string, sceneId: string) =>
    `${API_BASE}/api/v1/analyses/${analysisId}/scenes/${sceneId}/preview.jpg`,
  status: () => request<SystemStatus>("/api/v1/system/status"),
  satellites: () => request<Satellite[]>("/api/v1/satellites"),
  stations: () => request<GroundStation[]>("/api/v1/ground-stations"),
  groundTrack: (id: string, hours = 1.5) =>
    request<GroundTrack>(`/api/v1/satellites/${id}/ground-track?hours=${hours}&step_seconds=60`),
  passes: (stationId: string, hours = 24, minElevation = 0) =>
    request<PassWindow[]>(
      `/api/v1/ground-stations/${stationId}/passes?hours=${hours}&min_elevation=${minElevation}`,
    ),
  plans: () => request<ImagingPlan[]>("/api/v1/plans"),
  createRequest: (body: { name: string; aoi_geojson: object; priority?: number }) =>
    request<{ request: unknown; plans: ImagingPlan[] }>("/api/v1/requests", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};

export function jakartaAOI() {
  return {
    type: "Polygon",
    coordinates: [
      [
        [106.7, -6.35],
        [106.95, -6.35],
        [106.95, -6.1],
        [106.7, -6.1],
        [106.7, -6.35],
      ],
    ],
  };
}
