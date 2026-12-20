# Harts Dataset — Local-First Setup Guide

## Zero-Cost Quick Start (Windows / No Docker Required)

```powershell
.\scripts\start-local.bat
```

To stop:

```powershell
.\scripts\stop-local.bat
```

- Frontend: `http://localhost:5173`
- Backend API: `http://127.0.0.1:8000`
- OpenAPI Docs: `http://127.0.0.1:8000/docs`
- Harts Control Plane UI: `/app/harts/platform`
- Runtime Capability Probe: `GET /api/v1/harts/runtime/capabilities`

## Optional Docker Compose Stack

Core local stack (PostgreSQL + PostGIS, Redis, Backend, Frontend):

```powershell
docker compose -f deployment/docker-compose.local.yml up --build
```

Enable optional RabbitMQ broker (`workers` profile) and MLflow (`mlops` profile):

```powershell
docker compose -f deployment/docker-compose.local.yml --profile workers --profile mlops up --build
```

Copy `deployment/.env.example` to `.env` before customizing passwords or `JWT_SECRET_KEY`.

## Vercel Frontend Deployment

`frontend/vercel.json` is configured for Vite SPA routing. When deploying the frontend to Vercel:

1. Import the repository with **Root Directory** set to `frontend`.
2. Set `VITE_API_BASE_URL` to your reachable backend control-plane URL.
3. Local compute (DuckDB, Parquet lakehouse, local SQLite sources) stays on your local runtime — Vercel never accesses your filesystem directly.

## Resource Baseline

- **Lightweight Local Mode (SQLite + DuckDB + PyArrow):** ~2 CPU cores, 4 GB RAM, 1 GB disk.
- **Full Docker Mode (+ PostGIS + Redis + RabbitMQ + MLflow):** ~4 CPU cores, 8 GB RAM, 5 GB disk.
