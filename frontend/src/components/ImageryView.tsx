import { useCallback, useEffect, useState } from "react";
import { api, type Analysis, type AnalysisDetail, type WaterLayers } from "../api";
import { AREAS, boxPolygon, boxProblem, defaultScene, formatDay, formatKm2, type Box } from "../imagery";
import { ImageryMap } from "./ImageryMap";
import { WaterChart } from "./WaterChart";

const POLL_MS = 2000;
const CUSTOM = "Custom area";
const SIDES = ["West", "South", "East", "North"];

function daysAgo(days: number): string {
  return new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10);
}

function statusText(a: Analysis): string {
  if (a.status === "running") return `running ${Math.round(a.progress * 100)}%`;
  return a.status === "succeeded" ? "done" : a.status;
}

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

export function ImageryView() {
  const [analyses, setAnalyses] = useState<Analysis[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<AnalysisDetail | null>(null);
  const [sceneId, setSceneId] = useState<string | null>(null);
  const [layers, setLayers] = useState<WaterLayers | null>(null);
  const [showWater, setShowWater] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const [areaName, setAreaName] = useState(AREAS[0].name);
  const [corners, setCorners] = useState<string[]>(AREAS[0].box.map(String));
  const [from, setFrom] = useState(() => daysAgo(365));
  const [to, setTo] = useState(() => daysAgo(0));
  const [maxScenes, setMaxScenes] = useState(8);

  const box = corners.map((c) => (c.trim() === "" ? NaN : Number(c))) as Box;
  const problem = boxProblem(box) ?? (from > to ? "The start date is after the end date." : null);

  const refresh = useCallback(async () => {
    try {
      const rows = await api.analyses();
      setAnalyses(rows);
      setSelectedId((current) => current ?? rows[0]?.id ?? null);
      setError(null);
    } catch (e) {
      setError(message(e));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const waiting = analyses.some((a) => a.status === "queued" || a.status === "running");
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(() => void refresh(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [waiting, refresh]);

  const selected = analyses.find((a) => a.id === selectedId) ?? null;
  const selectedStatus = selected?.status;
  useEffect(() => {
    setDetail(null);
    setSceneId(null);
    if (!selectedId || selectedStatus !== "succeeded") return;
    let current = true;
    api
      .analysis(selectedId)
      .then((found) => {
        if (!current) return;
        setDetail(found);
        setSceneId(defaultScene(found.scenes)?.id ?? null);
      })
      .catch((e) => current && setError(message(e)));
    return () => {
      current = false;
    };
  }, [selectedId, selectedStatus]);

  useEffect(() => {
    setLayers(null);
    if (!detail || !sceneId) return;
    let current = true;
    api
      .waterLayers(detail.id, sceneId)
      .then((found) => current && setLayers(found))
      .catch((e) => current && setError(message(e)));
    return () => {
      current = false;
    };
  }, [detail, sceneId]);

  async function submit() {
    if (problem || sending) return;
    setSending(true);
    try {
      const created = await api.createAnalysis({
        name: areaName,
        aoi_geojson: boxPolygon(box),
        date_from: from,
        date_to: to,
        max_scenes: maxScenes,
      });
      setAnalyses((rows) => [created, ...rows]);
      setSelectedId(created.id);
      setError(null);
    } catch (e) {
      setError(message(e));
    } finally {
      setSending(false);
    }
  }

  const scenes = detail?.scenes ?? [];
  const scene = scenes.find((s) => s.id === sceneId) ?? null;
  const mapBox = scene?.preview_bounds ?? (boxProblem(box) ? AREAS[0].box : box);

  return (
    <div className="layout">
      <aside className="panel">
        <h2>New water analysis</h2>
        <label className="filter-row">
          Area
          <select
            className="text-input"
            value={areaName}
            onChange={(e) => {
              setAreaName(e.target.value);
              const preset = AREAS.find((a) => a.name === e.target.value);
              if (preset) setCorners(preset.box.map(String));
            }}
          >
            {[...AREAS.map((a) => a.name), CUSTOM].map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        <div className="field-pair">
          {SIDES.map((side, i) => (
            <label className="filter-row" key={side}>
              {side}
              <input
                className="text-input"
                type="number"
                step="0.01"
                value={corners[i]}
                onChange={(e) => {
                  setAreaName(CUSTOM);
                  setCorners(corners.map((c, j) => (i === j ? e.target.value : c)));
                }}
              />
            </label>
          ))}
          <label className="filter-row">
            From
            <input className="text-input" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
          </label>
          <label className="filter-row">
            To
            <input className="text-input" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
          </label>
        </div>
        <label className="filter-row">
          Up to {maxScenes} dates
          <input
            type="range"
            min={1}
            max={16}
            value={maxScenes}
            onChange={(e) => setMaxScenes(Number(e.target.value))}
          />
        </label>
        <div className="btn-row">
          <button className="primary" disabled={Boolean(problem) || sending} onClick={() => void submit()}>
            {sending ? "Sending…" : "Find water"}
          </button>
        </div>
        {(problem || error) && (
          <div className="error" role="alert">
            {problem ?? error}
          </div>
        )}

        <h2 style={{ marginTop: "1.25rem" }}>Analyses</h2>
        <div className="list">
          {analyses.length === 0 && <div className="timeline-item">Nothing analysed yet.</div>}
          {analyses.map((a) => (
            <button
              key={a.id}
              className={`list-item ${selectedId === a.id ? "active" : ""}`}
              onClick={() => setSelectedId(a.id)}
            >
              <strong>{a.name}</strong>
              <small>
                {formatDay(a.date_from)} – {formatDay(a.date_to)} · {statusText(a)}
              </small>
            </button>
          ))}
        </div>
      </aside>

      <div className="map-wrap">
        <ImageryMap
          box={mapBox}
          scene={scene}
          previewUrl={detail && scene ? api.previewUrl(detail.id, scene.id) : null}
          layers={layers}
          showWater={showWater}
        />
        <div className="map-overlay">
          {scene ? (
            <>
              {formatDay(scene.acquired_on)} · {Math.round(scene.clear_fraction * 100)}% clear
              <div className="map-legend">
                <span className="swatch water" /> Water
                <span className="swatch new-water" /> Water on usually dry ground
                <label>
                  <input type="checkbox" checked={showWater} onChange={(e) => setShowWater(e.target.checked)} /> Show
                </label>
              </div>
            </>
          ) : selected && selected.status !== "succeeded" ? (
            `${selected.name}: ${selected.error ?? statusText(selected)}`
          ) : (
            "Choose an area and a period to map its water"
          )}
        </div>
      </div>

      <aside className="panel">
        <h2>Water over time</h2>
        {scenes.length === 0 ? (
          <div className="timeline-item">Results appear here when an analysis is done.</div>
        ) : (
          <>
            <WaterChart scenes={scenes} selectedId={sceneId} onSelect={setSceneId} />
            <p className="kpi-meta">Water hidden by cloud is filled in from the other dates.</p>
            <table className="scene-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Water</th>
                  <th>New</th>
                  <th>Clear</th>
                </tr>
              </thead>
              <tbody>
                {scenes.map((s) => (
                  <tr key={s.id} className={s.id === sceneId ? "active" : ""} onClick={() => setSceneId(s.id)}>
                    <td>
                      {formatDay(s.acquired_on)}
                      {s.unusual ? " ▲" : ""}
                    </td>
                    <td>{formatKm2(s.total_water_km2)}</td>
                    <td>{formatKm2(s.new_water_km2)}</td>
                    <td>{Math.round(s.clear_fraction * 100)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {Boolean(detail?.unreadable_dates?.length) && (
              <p className="kpi-meta">
                Not downloaded: {detail?.unreadable_dates?.map(formatDay).join(", ")}. Run it again to include them.
              </p>
            )}
            {scenes.some((s) => s.unusual) && <p className="kpi-meta">▲ far from the usual water area</p>}
          </>
        )}
      </aside>
    </div>
  );
}
