import type { ImageryScene } from "./api";

/** West, south, east, north in degrees. */
export type Box = [number, number, number, number];

export const AREAS: Array<{ name: string; box: Box }> = [
  { name: "Jakarta coast", box: [106.7, -6.2, 106.95, -6.02] },
  { name: "Tonle Sap floodplain", box: [103.75, 13.05, 103.95, 13.25] },
];

export function boxPolygon([west, south, east, north]: Box) {
  return {
    type: "Polygon",
    coordinates: [
      [
        [west, south],
        [east, south],
        [east, north],
        [west, north],
        [west, south],
      ],
    ],
  };
}

/** Explain what is wrong with a box, or return null when it can be sent. */
export function boxProblem(box: Box): string | null {
  const [west, south, east, north] = box;
  if (!box.every(Number.isFinite)) return "Enter all four coordinates.";
  if (west >= east) return "West must be smaller than east.";
  if (south >= north) return "South must be smaller than north.";
  return null;
}

/** The scene shown first: the latest unusual one, otherwise the latest. */
export function defaultScene(scenes: ImageryScene[]): ImageryScene | null {
  return [...scenes].reverse().find((s) => s.unusual) ?? scenes[scenes.length - 1] ?? null;
}

/** Round axis ticks that enclose the values, starting from zero. */
export function axisTicks(max: number, count = 4): number[] {
  if (!(max > 0)) return [0, 1];
  const rough = max / count;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= rough) ?? rough;
  const ticks = [0];
  while (ticks[ticks.length - 1] < max) ticks.push(Number((ticks.length * step).toPrecision(6)));
  return ticks;
}

/** Areas keep three meaningful digits, so small ponds do not read as zero. */
export function formatKm2(value: number): string {
  if (value === 0) return "0 km²";
  if (value < 0.01) return "<0.01 km²";
  return `${value.toFixed(value < 10 ? 2 : value < 100 ? 1 : 0)} km²`;
}

export function formatDay(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}
