import { describe, expect, it } from "vitest";
import { errorMessage, type ImageryScene } from "./api";
import { AREAS, axisTicks, boxPolygon, boxProblem, defaultScene, formatDay, formatKm2 } from "./imagery";

const scene = (id: string, unusual = false) => ({ id, unusual }) as ImageryScene;

describe("imagery helpers", () => {
  it("closes the polygon ring", () => {
    const ring = boxPolygon(AREAS[0].box).coordinates[0];
    expect(ring).toHaveLength(5);
    expect(ring[0]).toEqual(ring[4]);
  });

  it("explains bad boxes", () => {
    expect(boxProblem([1, 2, 3, 4])).toBeNull();
    expect(boxProblem([3, 2, 1, 4])).toMatch(/West/);
    expect(boxProblem([1, 4, 3, 2])).toMatch(/South/);
    expect(boxProblem([NaN, 2, 3, 4])).toMatch(/all four/);
  });

  it("opens the latest unusual scene, or else the latest", () => {
    expect(defaultScene([scene("a", true), scene("b", true), scene("c")])?.id).toBe("b");
    expect(defaultScene([scene("a"), scene("b")])?.id).toBe("b");
    expect(defaultScene([])).toBeNull();
  });

  it("uses round ticks that enclose the maximum", () => {
    expect(axisTicks(37)).toEqual([0, 10, 20, 30, 40]);
    expect(axisTicks(0.3)).toEqual([0, 0.1, 0.2, 0.3]);
    expect(axisTicks(0)).toEqual([0, 1]);
  });

  it("formats areas and days", () => {
    expect(["0", "0.004", "3.456", "45.67", "214.2"].map((v) => formatKm2(Number(v)))).toEqual([
      "0 km²",
      "<0.01 km²",
      "3.46 km²",
      "45.7 km²",
      "214 km²",
    ]);
    expect(formatDay("2026-01-05")).toBe("5 Jan 2026");
  });

  it("reads errors from both kinds of backend", () => {
    expect(errorMessage('{"error":"invalid id"}', "x")).toBe("invalid id");
    expect(errorMessage('{"detail":[{"msg":"Value error, the area is too big"}]}', "x")).toBe("the area is too big");
    expect(errorMessage("", "Bad Gateway")).toBe("Bad Gateway");
  });
});
