# Architecture

OrbitalOps Console is a local, production-shaped monorepo that mirrors a Spacecraft Control Subsystem (SCS) operator portal.

## Services

| Service | Protocol | Responsibility |
|---------|----------|----------------|
| `orbit-service` | gRPC `:50051` + HTTP health `:8082` | TLE propagation, ground-track samples, AOS/LOS pass search |
| `planning-service` | REST `:8081` | Fleet/stations CRUD reads, observation requests, draft imaging plans, command sequence JSON |
| `vision-service` | REST `:8083` (Python) | Sentinel-2 search, water segmentation, polygons and time series |
| `api-gateway` | REST `:8080` | BFF, CORS, system status aggregation, reverse-proxy to planning and vision |
| `frontend` | HTTP `:5173` / `:80` | Operator UI (fleet, Deck.gl tracks, passes, planning timeline, imagery) |
| `postgres` | `:5432` | Durable planning state, imagery job queue and results |

## Clean architecture (Go)

Each Go service follows:

```
cmd/server          → composition root
internal/domain     → entities + ports
internal/usecase    → application services
internal/adapter/*  → HTTP/gRPC/Postgres/clients
```

Orbit propagation uses a Keplerian propagator derived from TLE mean elements (SGP4-class workflow). Pass search evaluates elevation vs ground stations over a time window.

## Data flow

1. UI loads satellites + stations via gateway → planning-service / Postgres  
2. Ground track: planning asks orbit-service gRPC `Propagate`  
3. Passes: planning fans out concurrent `FindPasses` per satellite  
4. Observation request: planning stores AOI, scores nearest overflights, writes draft plans + mock command sequence  

## Imagery analysis

```
POST /analyses → row in imagery_analyses (queued)
worker claims it → catalogue search → for each date:
    read 6 bands + cloud mask → tiled ONNX inference → water mask
all dates → usual water → new water, unusual dates → polygons in Postgres
```

- **Queue.** The worker claims rows with `FOR UPDATE SKIP LOCKED`, so replicas never share a job. A job without a heartbeat for five minutes is retried, at most three times.
- **Reading.** Scenes are cloud-optimised GeoTIFFs; only the requested window is read, onto one 10 m UTM grid.
- **Clouds.** Hidden pixels are filled with the usual state of the ground, so a cloudy date does not look like a drought.
- **Unusual dates.** A date is flagged when its water area is far from the median (robust z-score above 3.5) and differs by more than 5%.
- **One source of normalisation.** It is stored inside the network, so training and serving cannot drift apart.

## Reliability practices

- Health (`/healthz`) and readiness (`/readyz`) on services  
- Request IDs via chi middleware / gateway headers  
- Context timeouts on outbound gRPC and HTTP  
- Goroutine fan-out for constellation-scale pass search  
- SQL migrations with `golang-migrate`  
- CI: Go tests + pytest with a real Postgres + frontend Vitest + Docker image builds  

## Local runtime

`docker compose up --build` starts the full stack. Migrations run as a one-shot Compose service before planning starts.
