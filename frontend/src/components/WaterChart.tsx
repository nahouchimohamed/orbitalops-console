import { useState } from "react";
import type { ImageryScene } from "../api";
import { axisTicks, formatDay, formatKm2 } from "../imagery";

const W = 320;
const H = 190;
const PAD = { left: 40, right: 14, top: 14, bottom: 26 };

type Props = {
  scenes: ImageryScene[];
  selectedId: string | null;
  onSelect: (id: string) => void;
};

/** Water area per acquisition day. Hover or focus a day to read it, click to open its map. */
export function WaterChart({ scenes, selectedId, onSelect }: Props) {
  const [hovered, setHovered] = useState<string | null>(null);
  if (scenes.length === 0) return null;

  const times = scenes.map((s) => Date.parse(s.acquired_on));
  const first = times[0];
  const span = Math.max(times[times.length - 1] - first, 1);
  const ticks = axisTicks(Math.max(...scenes.map((s) => s.total_water_km2)));
  const top = ticks[ticks.length - 1];
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const points = scenes.map((scene, i) => ({
    scene,
    x: scenes.length === 1 ? PAD.left + plotW / 2 : PAD.left + ((times[i] - first) / span) * plotW,
    y: PAD.top + plotH * (1 - scene.total_water_km2 / top),
  }));
  const active = points.find((p) => p.scene.id === (hovered ?? selectedId));

  // Each day answers to the pointer over the whole strip that is closest to it.
  const strips = points.map((p, i) => {
    const left = i === 0 ? 0 : (points[i - 1].x + p.x) / 2;
    const right = i === points.length - 1 ? W : (p.x + points[i + 1].x) / 2;
    return { left, width: right - left };
  });

  return (
    <figure className="water-chart">
      <figcaption>Water area, km²</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="group" aria-label="Water area per acquisition day">
        {ticks.map((tick) => {
          const y = PAD.top + plotH * (1 - tick / top);
          return (
            <g key={tick}>
              <line x1={PAD.left} x2={W - PAD.right} y1={y} y2={y} className="chart-gridline" />
              <text x={PAD.left - 6} y={y + 3} textAnchor="end" className="chart-tick">
                {tick}
              </text>
            </g>
          );
        })}
        {active && (
          <line x1={active.x} x2={active.x} y1={PAD.top} y2={PAD.top + plotH} className="water-crosshair" />
        )}
        <polyline points={points.map((p) => `${p.x},${p.y}`).join(" ")} className="water-line" />
        {points.map(({ scene, x, y }) => (
          <g key={scene.id}>
            <circle cx={x} cy={y} r={4.5} className={scene.unusual ? "water-dot unusual" : "water-dot"} />
            {scene.unusual && (
              <text x={x} y={y - 9} textAnchor="middle" className="chart-value">
                ▲
              </text>
            )}
          </g>
        ))}
        <text x={points[0].x} y={H - 8} textAnchor={scenes.length === 1 ? "middle" : "start"} className="chart-tick">
          {formatDay(scenes[0].acquired_on)}
        </text>
        {scenes.length > 1 && (
          <text x={W - PAD.right} y={H - 8} textAnchor="end" className="chart-tick">
            {formatDay(scenes[scenes.length - 1].acquired_on)}
          </text>
        )}
        {points.map(({ scene }, i) => (
          <rect
            key={scene.id}
            x={strips[i].left}
            y={0}
            width={strips[i].width}
            height={H}
            className="water-hit"
            role="button"
            tabIndex={0}
            aria-label={`${formatDay(scene.acquired_on)}, ${formatKm2(scene.total_water_km2)}${scene.unusual ? ", unusual" : ""}`}
            onPointerEnter={() => setHovered(scene.id)}
            onPointerLeave={() => setHovered(null)}
            onFocus={() => setHovered(scene.id)}
            onBlur={() => setHovered(null)}
            onClick={() => onSelect(scene.id)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onSelect(scene.id);
              }
            }}
          />
        ))}
      </svg>
      <div className="water-readout">
        {active && (
          <>
            <strong>{formatKm2(active.scene.total_water_km2)}</strong>
            <span>
              {formatDay(active.scene.acquired_on)}
              {active.scene.unusual ? " · ▲ unusual" : ""}
            </span>
          </>
        )}
      </div>
    </figure>
  );
}
