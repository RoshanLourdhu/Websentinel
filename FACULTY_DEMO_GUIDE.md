# WebSentinel 2.0 — Faculty Demonstration Guide

## 1. Project Overview
**WebSentinel 2.0** is an **Intelligent Website Monitoring and Reliability Analytics Platform** built with FastAPI, Uvicorn, dual-backend SQLite/PostgreSQL persistence, and a responsive HTML/CSS/JavaScript telemetry dashboard.

---

## 2. Problem Statement
Modern web services depend on DNS resolution, TCP reachability, valid TLS certificates, and low-latency HTTP responses. Without automated multi-stage telemetry, teams struggle to:
- Distinguish between DNS failures, TCP timeouts, TLS handshake/expiry issues, and HTTP 5xx errors.
- Track availability, TTFB, and total response latency over time without manual checks.
- Detect outages early, deduplicate noisy alerts, and measure incident MTTR/MTBF.

---

## 3. Solution
WebSentinel 2.0 continuously probes configured HTTPS/HTTP targets across all four network layers (DNS → TCP → TLS → HTTP), stores structured telemetry in a relational database, evaluates incident lifecycles and alert rules automatically, computes reliability analytics, and presents everything in a single-page dashboard—with strict SSRF protection and read-only public demo safeguards.

---

## 4. System Architecture
- **Frontend:** Vanilla HTML/CSS/JS (`index.html`, `static/css/app.css`, `static/js/app.js`, `charts.js`) served directly by FastAPI on the same origin.
- **FastAPI Backend (`websentinel/server.py`):** Exposes `/`, `/healthz`, `/report.csv`, and `/api/v2/*` REST endpoints, protected by `read_only_demo_guard` middleware.
- **Monitoring Engine (`websentinel/scheduler.py`):** In-process `SweepScheduler` daemon thread (single-worker Uvicorn) ticking every 15s and executing concurrent `ThreadPoolExecutor` sweeps for due targets.
- **Multi-Stage Probes (`websentinel/prober.py`, `websentinel/security.py`):** Performs SSRF-validated DNS resolution + IP pinning, TCP connect timing, TLS handshake + certificate expiry inspection, and HTTP TTFB/status/keyword verification.
- **Dual Database Layer (`websentinel/db.py`, `websentinel/storage.py`, `websentinel/migrations.py`):**
  - **Local Development:** SQLite (`sentinel.db`) with WAL mode and foreign keys enabled.
  - **Cloud Production:** Neon PostgreSQL Free via `psycopg` 3 and `psycopg_pool` when `DATABASE_URL` is configured.
- **Analytics & Dataset Quality (`websentinel/analytics.py`, `websentinel/dataset.py`):** Aggregates uptime %, P50/P95 latency, hourly buckets, and dataset completeness/readiness metrics.
- **Alert & Incident Management (`websentinel/incidents.py`, `websentinel/alerts.py`):** Opens/resolves incidents on consecutive failures/recoveries, calculates MTTR/MTBF, and deduplicates alerts across rules.
- **Optional Local AI Integration (`websentinel/assistant.py`):** Connects to a local Ollama instance if configured; degrades gracefully to deterministic telemetry summaries when Ollama is unavailable.

---

## 5. Live Demonstration Sequence (12 Steps)
1. **Open the application:** Navigate to the public Render HTTPS URL (or `http://127.0.0.1:8767` locally).
2. **Show the Overview Dashboard:** Highlight overall uptime, average latency, active targets, and hourly trend charts.
3. **Show Monitored Targets (`Website Management`):** Display the 18 tracked websites and their intervals/thresholds.
4. **Open Target Details (`Website Intelligence`):** Click a target to inspect DNS records, security headers score, and TLS certificate details.
5. **Explain Historical Monitoring Records:** Point out the 2,307+ historical check records preserved from SQLite into Neon PostgreSQL.
6. **Show Availability & Latency (`Performance Analytics` / `Network Intelligence`):** Show DNS, TCP, TLS, TTFB, and total response breakdowns.
7. **Show Alerts (`Alert Centre`):** Show deduplicated alerts, severity levels, and rule thresholds.
8. **Show Incidents (`Incident Management`):** Show historical outages, open/resolved status, and MTTR/MTBF metrics.
9. **Show Analytics & Reports (`Reports & Exports`):** Demonstrate summary metrics and CSV export (`/report.csv` with CSV formula-injection neutralization).
10. **Explain PostgreSQL Persistence:** Show `/healthz` confirming `"backend": "postgresql"` and `"schema_version": 4` backed by Neon.
11. **Explain Security Restrictions:** Demonstrate that adding/deleting targets in public demo mode is blocked (`HTTP 403`) and private/localhost URLs are rejected by SSRF validation.
12. **Explain Render Free Limitations:** Note the 15-minute inactivity sleep (~30–60s cold start) and explain that `SweepScheduler` pauses during sleep without fabricating missed checks.

---

## 6. Key Faculty Q&A Talking Points

- **Why FastAPI?** High-performance ASGI framework with automatic Pydantic request validation, lifespan hooks for clean scheduler/pool startup & shutdown, and native static file + JSON API serving.
- **Why PostgreSQL?** Provides ACID transactions, strict foreign-key integrity, concurrent multi-request safety, and durable cloud persistence across container restarts (unlike ephemeral local container filesystems).
- **Why Neon?** Serverless PostgreSQL with a permanent Free tier (1 GB storage, built-in PgBouncer pooling up to 10,000 connections, 6-hour point-in-time restore, and scale-to-zero compute).
- **Why Render?** Supports Python/Docker web services on a Free tier with automatic HTTPS, `render.yaml` Blueprint IaC, secret environment variables, and `/healthz` monitoring.
- **Why SQLite locally?** Zero-configuration local development (`sentinel.db` with WAL mode) while `DATABASE_URL` switches seamlessly to PostgreSQL in the cloud using the same codebase.
- **How does the monitoring scheduler work?** `SweepScheduler` runs in a single Uvicorn process, wakes every 15s, queries targets whose elapsed time since `last_checked` ≥ `interval_sec`, and probes them concurrently via `ThreadPoolExecutor`.
- **How are DNS, TCP, TLS, and HTTP checked?** `prober.py` times DNS resolution (`socket.getaddrinfo`), TCP socket connect, TLS handshake + peer certificate `notAfter` days remaining, and HTTP TTFB + status code + optional keyword match.
- **How are incidents detected?** `incidents.py` tracks consecutive failures per target (`failure_threshold`), opens a single active incident on outage, and automatically resolves it with duration/MTTR when a subsequent probe succeeds.
- **How does the application prevent SSRF?** `security.py` enforces `http`/`https` schemes, restricts ports to `80`/`443`, blocks `localhost`/`.local`/`.internal` and cloud metadata IPs (`169.254.169.254`), resolves DNS before connecting, rejects any private/loopback/link-local/reserved IP, and re-validates every redirect hop.
- **What happens when Render Free sleeps?** After 15 minutes with no inbound HTTP traffic, Render spins down the container (pausing `SweepScheduler` until the next HTTP request wakes it in ~30–60s). No missed checks are fabricated.
- **How is historical data preserved?** All historical targets, checks, incidents, alerts, and settings live in Neon PostgreSQL (surviving Render sleeps and redeploys), while the original local `sentinel.db` remains backed up and unmodified.
