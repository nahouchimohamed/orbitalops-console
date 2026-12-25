# OrbitalOps Console

Production-shaped **Spacecraft Control Subsystem (SCS) lite** for a small SAR constellation.

Operators can:

1. Load a seeded satellite fleet (TLE-backed)
2. Visualize predicted **ground tracks** on a map
3. Compute ground-station **AOS/LOS** pass windows
4. Submit an observation request (AOI) and review a **draft imaging plan**
5. Export a mock **command sequence** JSON for the human-in-the-loop workflow
6. Map **water and floods** in real Sentinel-2 images and follow them over time

![Water mapped on the Jakarta coast](docs/imagery.jpg)

## Water detection

Pick an area and a period. The vision service finds Sentinel-2 scenes in a public catalogue, masks clouds, runs a PyTorch-trained segmentation network and returns water polygons, areas in km² and unusual dates.

IoU on held-out images. Bolivia was never seen in training, and "haze removed" imitates the images the live service reads:

| Method | Test | Test, haze removed | Bolivia | Bolivia, haze removed |
|---|---|---|---|---|
| **Optical network (deployed)** | 0.85 | 0.84 | 0.79 | 0.80 |
| Radar + optical network | 0.84 | 0.83 | 0.76 | 0.75 |
| Radar network | 0.64 | 0.64 | 0.65 | 0.65 |
| MNDWI threshold | 0.79 | 0.80 | 0.70 | 0.57 |
| NDWI threshold | 0.73 | 0.67 | 0.79 | 0.44 |
| Otsu on radar | 0.21 | 0.21 | 0.35 | 0.35 |

The network beats the classical methods on the test split. On Bolivia it only ties with a simple NDWI threshold on the original images. Intervals, failure cases and limits are in the [model card](docs/water-model.md).

Model files are kept out of Git. Train and export one with the commands in the model card, or [bring your own](docs/water-model.md#use-your-own-model), and put it in `services/vision-service/models/`. Everything else runs without it.

## Architecture

```
React UI  →  api-gateway (REST BFF)  →  planning-service (REST + Postgres)
                      ↓            ↘  orbit-service (gRPC / SGP4)
                vision-service (Python, REST + Postgres queue)  →  Sentinel-2 archive
```

See [docs/architecture.md](docs/architecture.md).

## Stack

| Layer | Tech |
|-------|------|
| Frontend | React, TypeScript, Vite, Deck.gl, MapLibre |
| Gateway | Go, chi, REST |
| Planning | Go, chi, Postgres, golang-migrate |
| Orbit | Go, gRPC, SGP4 (`go-satellite`) |
| Vision | Python, PyTorch, ONNX Runtime, FastAPI, Rasterio, GeoPandas, Shapely |
| Runtime | Docker Compose, Terraform for AWS (vision service) |

## Quick start

```bash
docker compose up --build
```

- UI: http://localhost:5173  
- API gateway: http://localhost:8080  
- Planning: http://localhost:8081  
- Vision: http://localhost:8083  
- Orbit gRPC: localhost:50051  
- Postgres: localhost:5432, or set `POSTGRES_PORT` if that port is taken  

```bash
# run migrations (also runs on planning-service startup)
docker compose run --rm migrate

# tests
make test
```

## Demo flow

1. Open the UI → fleet table loads seeded StriX-like satellites  
2. Select a satellite → ground track renders on the map  
3. Pick a ground station → upcoming AOS/LOS windows appear  
4. Draw / submit an AOI observation request → draft plan + timeline  
5. Export command sequence JSON  
6. Open **Imagery** → keep "Jakarta coast" → **Find water** (needs a model and internet; each date takes from seconds to about a minute to download)  

## License

MIT
