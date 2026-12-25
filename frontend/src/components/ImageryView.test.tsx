import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, type AnalysisDetail } from "../api";
import { ImageryView } from "./ImageryView";

vi.mock("./ImageryMap", () => ({ ImageryMap: () => <div data-testid="map" /> }));

const scene = (id: string, day: string, water: number, unusual = false) => ({
  id,
  acquired_on: day,
  clear_fraction: 0.9,
  water_km2: water,
  total_water_km2: water,
  new_water_km2: 0,
  unusual,
  preview_bounds: [106, -7, 107, -6] as [number, number, number, number],
});

const done: AnalysisDetail = {
  id: "one",
  name: "Jakarta coast",
  date_from: "2026-01-01",
  date_to: "2026-03-01",
  status: "succeeded",
  progress: 1,
  created_at: "2026-03-01T00:00:00Z",
  scenes: [scene("s1", "2026-01-05", 20), scene("s2", "2026-02-04", 31, true), scene("s3", "2026-02-20", 21)],
};

beforeEach(() => {
  vi.spyOn(api, "analyses").mockResolvedValue([done]);
  vi.spyOn(api, "analysis").mockResolvedValue(done);
  vi.spyOn(api, "waterLayers").mockResolvedValue({
    water: { type: "FeatureCollection", features: [] },
    new_water: { type: "FeatureCollection", features: [] },
  });
});
afterEach(() => vi.restoreAllMocks());

it("opens the unusual date and switches when another day is clicked", async () => {
  render(<ImageryView />);
  await waitFor(() => expect(api.waterLayers).toHaveBeenLastCalledWith("one", "s2"));
  fireEvent.click(screen.getByRole("button", { name: /5 Jan 2026/ }));
  await waitFor(() => expect(api.waterLayers).toHaveBeenLastCalledWith("one", "s1"));
});

it("sends the chosen area and shows a rejected request", async () => {
  const create = vi.spyOn(api, "createAnalysis").mockRejectedValue(new Error("the area is too big"));
  render(<ImageryView />);
  fireEvent.click(screen.getByRole("button", { name: "Find water" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("the area is too big");
  expect(create.mock.calls[0][0]).toMatchObject({ name: "Jakarta coast", max_scenes: 8 });
});

it("blocks an impossible area before sending it", async () => {
  render(<ImageryView />);
  fireEvent.change(screen.getByLabelText("West"), { target: { value: "150" } });
  expect(screen.getByRole("alert")).toHaveTextContent("West must be smaller than east.");
  expect(screen.getByRole("button", { name: "Find water" })).toBeDisabled();
});
