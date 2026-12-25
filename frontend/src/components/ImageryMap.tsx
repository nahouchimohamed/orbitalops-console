import { useMemo } from "react";
import DeckGL from "@deck.gl/react";
import { BitmapLayer, GeoJsonLayer } from "@deck.gl/layers";
import { WebMercatorViewport, type Layer } from "@deck.gl/core";
import { Map } from "react-map-gl/maplibre";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { ImageryScene, WaterLayers } from "../api";
import type { Box } from "../imagery";

type Props = {
  box: Box;
  scene: ImageryScene | null;
  previewUrl: string | null;
  layers: WaterLayers | null;
  showWater: boolean;
};

function fit([west, south, east, north]: Box) {
  // The real size is unknown before mount, so fit a typical panel and leave a margin.
  const { longitude, latitude, zoom } = new WebMercatorViewport({ width: 700, height: 600 }).fitBounds(
    [
      [west, south],
      [east, north],
    ],
    { padding: 30 },
  );
  return { longitude, latitude, zoom };
}

export function ImageryMap({ box, scene, previewUrl, layers, showWater }: Props) {
  const key = box.join(",");
  const view = useMemo(() => fit(box), [key]);

  const drawn = [
    scene &&
      previewUrl &&
      new BitmapLayer({
        id: `preview-${scene.id}`,
        image: previewUrl,
        bounds: scene.preview_bounds,
      }),
    layers &&
      showWater &&
      new GeoJsonLayer({
        id: `water-${scene?.id}`,
        data: layers.water as never,
        getFillColor: [61, 184, 255, 90],
        getLineColor: [61, 184, 255, 255],
        lineWidthMinPixels: 1,
        pickable: true,
      }),
    layers &&
      showWater &&
      new GeoJsonLayer({
        id: `new-water-${scene?.id}`,
        data: layers.new_water as never,
        getFillColor: [240, 195, 90, 150],
        getLineColor: [240, 195, 90, 255],
        lineWidthMinPixels: 1,
        pickable: true,
      }),
  ].filter(Boolean) as Layer[];

  return (
    <DeckGL
      key={key}
      initialViewState={view}
      controller={true}
      layers={drawn}
      getTooltip={({ object }) =>
        object?.properties?.area_km2 ? `${object.properties.area_km2.toFixed(3)} km² of water` : null
      }
      style={{ position: "absolute", inset: "0", width: "100%", height: "100%" }}
    >
      <Map
        reuseMaps
        mapLib={maplibregl as unknown as never}
        mapStyle="https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json"
        attributionControl={false}
      />
    </DeckGL>
  );
}
