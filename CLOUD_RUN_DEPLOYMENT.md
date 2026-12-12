# WebSentinel 2.0 — Google Cloud Run Deployment Guide

## 1. Architecture & Container Configuration
- **Base Image:** `python:3.11-slim` (`Dockerfile`)
- **Entry Point:** `python -m websentinel.server` (exec-form `CMD` so `SIGTERM` triggers Uvicorn + FastAPI lifespan `scheduler.stop()` cleanly)
- **Port & Host Binding:** Reads Cloud Run's `PORT` env var (default `8080` in Cloud Run, `8767` locally) and binds `0.0.0.0` automatically when `PORT` or `K_SERVICE` is present.
- **Health Check:** `GET /healthz` verifies SQLite schema v4 and `SweepScheduler` liveness (`running: true`, `scheduler_active: true`).

## 2. Single-Instance Scheduler Requirement
Because WebSentinel runs an in-process `SweepScheduler`, Cloud Run **must** be deployed with:
- `--min-instances=1`
- `--max-instances=1`
- `--no-cpu-throttling` (CPU always allocated so scheduled checks continue while idle)

## 3. SQLite Persistence Limitations (Important)
- Cloud Run container filesystems are **ephemeral**.
- `sentinel.db.seed` (a clean `sqlite3.Connection.backup()` snapshot of `sentinel.db`, excluding `-wal`/`-shm` files) is copied to `/app/sentinel.db` as an initial read/write demo database.
- **Monitoring checks recorded after deployment will be lost whenever the Cloud Run instance restarts or is replaced.**
- Do **not** mount SQLite WAL directly onto Cloud Storage FUSE (file-locking incompatibility).
- **Durable Production Path:** For persistent multi-month history, migrate `websentinel/storage.py` and `migrations.py` from `sqlite3` to Cloud SQL (PostgreSQL) via `psycopg`/`asyncpg` and SQLAlchemy/Alembic.

## 4. Public Demo Security (`WEBSENTINEL_READ_ONLY_DEMO=true`)
- When `WEBSENTINEL_READ_ONLY_DEMO=true` (enabled by default in `Dockerfile`), all read endpoints (`GET /`, `GET /healthz`, `GET /api/v2/*`) and safe read-only interactive checks (`POST /api/v2/targets/{id}/check`, `POST /api/v2/targets/verify`, `POST /api/v2/assistant/query`) remain available.
- Administrative mutations (`POST/PATCH/DELETE /api/v2/targets`, incident/alert status updates, notification channel creation, dataset pruning, settings updates) return `HTTP 403` unless `X-Admin-Token` matches `WEBSENTINEL_ADMIN_TOKEN`.
- SSRF protections (`WEBSENTINEL_ALLOW_PRIVATE_TARGETS=false`) remain strictly enforced.

## 5. Deployment Command (After Enabling Billing)
```bash
gcloud run deploy websentinel \
  --source . \
  --project dermavision-ai-499709 \
  --region asia-south1 \
  --allow-unauthenticated \
  --min-instances 1 \
  --max-instances 1 \
  --no-cpu-throttling \
  --memory 1Gi \
  --port 8080
```

## 6. Cost & Cleanup
- With `--min-instances=1` and `--no-cpu-throttling` (always-allocated CPU), Cloud Run incurs continuous vCPU + memory charges while active.
- **To stop all ongoing charges after the faculty demo:**
```bash
gcloud run services delete websentinel --project dermavision-ai-499709 --region asia-south1
```
