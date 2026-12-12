# WebSentinel 2.0

**Intelligent Website Reliability, Performance and Network Monitoring Platform.**

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688.svg)](https://fastapi.tiangolo.com/)
[![SQLite](https://img.shields.io/badge/SQLite-WAL%20Mode-003B57.svg)](https://www.sqlite.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

### 🚀 Live Application

**WebSentinel 2.0 — Live Demo**

[![Visit Live Application](https://img.shields.io/badge/Visit%20Live%20Application-websentinel.onrender.com-brightgreen?style=for-the-badge)](https://websentinel.onrender.com)

**[Visit Live Application](https://websentinel.onrender.com)**

https://websentinel.onrender.com

The application is publicly deployed and available for mentor, faculty, and project reviewer verification. *(Note: Hosted on Render Free, which may spin down after 15 minutes of inactivity and take ~30–60 seconds on cold start.)*

**Deployment Details:**
- Hosting: Render
- Database: Neon PostgreSQL
- Backend: FastAPI
- Frontend: HTML, CSS, JavaScript
- Database architecture: PostgreSQL for cloud deployment and SQLite for local development.

---

## 1. Project Overview

**WebSentinel 2.0** is a self-hosted website reliability, performance analytics, network intelligence, and operational monitoring platform. It continuously probes registered HTTP/HTTPS endpoints from an SSRF-protected backend, decomposes every connection into DNS, TCP, TLS, Time to First Byte (TTFB), and total latency phases, tracks SSL certificate expiry and security headers, detects incidents, dispatches alerts, and provides a grounded local AI diagnostic assistant.

Every measurement displayed in WebSentinel 2.0 originates from real live probes or explicitly labeled external sources—unavailable metrics remain SQL `NULL` (rendered as `N/A`) rather than fabricated or zero-filled values.

---

## 2. Problem Statement

Website operators, developers, and small engineering teams need continuous visibility into whether their web properties are reachable, fast, and properly secured. Relying on manual checks or basic HTTP status pings leaves critical blind spots:

- **Silent Latency Regressions:** A site returning `HTTP 200` may still suffer severe DNS, TCP, TLS, or backend TTFB delays.
- **Certificate Outages:** Expired or misconfigured SSL/TLS certificates cause immediate browser failures.
- **Unstructured Failure History:** Without automated incident tracking, MTTR/MTBF metrics, and persistent check history, teams cannot distinguish transient blips from recurring outages.
- **External vs. Local Blind Spots:** Hosted SaaS monitors often hide raw timing data, lock telemetry behind paywalls, or send internal queries to external clouds.

---

## 3. Proposed Solution

WebSentinel 2.0 solves these challenges with a lightweight, local-first observability platform built on **FastAPI**, **SQLite (WAL mode)**, and a dark-themed single-page dashboard:

- **Decomposed Real-Time Probing:** Measures DNS resolution, TCP connect, TLS handshake, TTFB, total response time, HTTP status, response size, and redirect chains using high-resolution `time.perf_counter()` timing.
- **SSRF-Safe Onboarding:** Normalizes URLs, blocks private/loopback/link-local/metadata IP ranges, pins DNS resolutions, and validates redirect hops before any probe executes.
- **Automated Incident & Alert Lifecycle:** Detects consecutive failures, tracks `open` / `acknowledged` / `resolved` incidents with MTTR/MTBF calculations, and supports webhook and SMTP email notifications.
- **Data Quality & Local AI:** Audits dataset completeness, preserves historical records via safe `.jsonl.gz` archival, and grounds a local **Ollama** AI assistant in read-only SQLite telemetry.

---

## 4. Key Features

- **Website Management:** Add, edit, pause, resume, verify, and remove monitored targets with duplicate normalized-URL detection and configurable check intervals and latency thresholds.
- **Automated Website Monitoring:** Non-overlapping background interval scheduler (`SweepScheduler`) executing concurrent probes with live `/healthz` scheduler state reporting.
- **Website Availability Monitoring:** Tracks `is_up`, HTTP status distributions, redirect handling (`301`/`302`), and categorized errors (`dns_error`, `tcp_error`, `tls_error`, `timeout`, `http_4xx`/`http_5xx`, `redirect_limit_exceeded`).
- **DNS Intelligence:** Measures DNS resolution latency (`dns_ms`) and records resolved IPv4/IPv6 addresses with dual-stack fallback across SSRF-validated IPs.
- **TCP Connection Monitoring:** Measures raw socket connection latency (`tcp_ms`) to pinned IP addresses.
- **TLS Handshake Monitoring:** Measures TLS negotiation timing (`tls_ms`), TLS protocol version, and negotiated cipher suite (`NULL` for plain HTTP).
- **HTTP Response Monitoring:** Captures HTTP status codes, TTFB (`ttfb_ms`), total response time (`total_ms`), response byte size, and redirect counts.
- **Performance Analytics:** Computes fleet and per-website uptime percentages, average/median/P95/P99 latency percentiles, and historical trend charts across configurable time windows (`1h`, `24h`, `7d`, `30d`, `all`).
- **Network Intelligence:** Combines local probe timings with optional third-party **RIPE Atlas** and **HTTP Archive** adapters (clearly separated from local checks, with transparent empty states when unconfigured or unavailable).
- **SSL Certificate Monitoring:** Extracts certificate issuer, expiration timestamp, and days remaining, surfacing expiring/expired certificate warnings.
- **Incident Management:** Opens incidents on configurable failure thresholds, prevents duplicate incidents during ongoing outages, auto-resolves on recovery, and computes MTTR/MTBF.
- **Alert Management:** Deduplicated rule-based alerting across outage, repeated HTTP/DNS failures, TLS failure, latency threshold, SSL expiry, and recovery events with cooldown periods.
- **Notification Settings:** Environment-driven SMTP email and HMAC-signed webhook configuration, alert rule toggles, delivery history (`pending`, `sent`, `failed`, `partial`, `ui_only`), and live test delivery.
- **Dataset Quality and Management:** Evaluates missing-value rates, duplicate timestamps, historical span, and backend ML readiness gates before permitting model training.
- **Data Retention and Archival:** Retains monitoring history indefinitely by default and exports pruned records to gzipped JSONL (`archives/`) before manual deletion.
- **AI Assistant:** Integrates with local **Ollama** (`/api/tags` discovery and `/api/chat` inference) using structured read-only SQLite telemetry context, falling back to an explicitly labeled deterministic telemetry summary when Ollama is unavailable.

*(Note: Backend ML pipelines—Isolation Forest anomaly detection, rolling linear latency forecasting, and the separate NAB external benchmark model—remain implemented and accessible via `/api/v2/ml/*` REST endpoints, but are not currently exposed as a standalone UI page.)*

---

## 5. System Architecture

```mermaid
flowchart TB
    UI["Frontend SPA (index.html + static/js/app.js + static/css/app.css)"]
    API["FastAPI Application (websentinel/server.py)"]
    SCHED["Background Scheduler (websentinel/scheduler.py)"]
    PROBER["SSRF-Safe Prober (websentinel/prober.py + websentinel/security.py)"]
    INC["Incident & Alert Engine (websentinel/incidents.py + websentinel/alerts.py)"]
    DB["SQLite WAL Database (sentinel.db via websentinel/storage.py)"]
    EXT["Optional External Adapters (websentinel/external.py: CrUX, RIPE Atlas, HTTP Archive, Tranco)"]
    ML["Backend ML & NAB Benchmark (websentinel/ml.py + websentinel/benchmark_ml.py)"]
    AI["Local Ollama Assistant (websentinel/assistant.py)"]

    UI <--> API
    SCHED --> PROBER
    PROBER --> INC
    API --> DB
    PROBER --> DB
    INC --> DB
    EXT --> DB
    ML --> DB
    AI --> DB
```

- **Frontend:** Vanilla HTML, CSS, and modular ES JavaScript (`index.html`, `static/css/app.css`, `static/js/app.js`, `static/js/charts.js`).
- **Backend:** Python 3.11+, **FastAPI**, and **Uvicorn** (`app.py`, `websentinel/`).
- **Database:** **SQLite** in **WAL mode** (`PRAGMA journal_mode=WAL`, `PRAGMA foreign_keys=ON`, Schema v4).
- **Analytics & Backend ML:** **Pandas**, **NumPy**, **Scikit-learn**, and **joblib** powering dataset quality checks, readiness gates, and backend anomaly/forecasting pipelines.
- **AI Integration:** Local **Ollama** HTTP API (`http://127.0.0.1:11434`) with deterministic telemetry fallback.

---

## 6. Application Screenshots

### Overview Dashboard
Displays fleet-wide KPIs (total, online, offline, paused targets, average uptime, average latency, active incidents, SSL warnings), interactive trend charts, and recent incidents.
![Overview Dashboard](docs/screenshots/dashboard.png)

### Website Management
Provides target registration, URL normalization, verification, interval/threshold configuration, and pause/resume/delete controls.
![Website Management](docs/screenshots/website_management.png)

### Website Authenticity & Initial Assessment
Performs on-demand technical onboarding checks for DNS resolution, HTTP status, redirect chains, TLS certificates, and HTTP security headers.
![Website Authenticity and Initial Assessment](docs/screenshots/website_authenticity.png)

### Performance Analytics
Tracks per-website uptime, latency percentiles (median, P95, P99), HTTP status code distribution, and historical latency trends.
![Performance Analytics](docs/screenshots/performance.png)

### Network Intelligence
Breaks down DNS, TCP, TLS, and TTFB timings alongside a compact panel for optional external RIPE Atlas and HTTP Archive observations.
![Network Intelligence](docs/screenshots/network.png)

### SSL Security Centre
Monitors SSL certificate issuers, expiration countdowns, TLS protocol/cipher details, and observed security headers.
![SSL Security Centre](docs/screenshots/ssl_security.png)

### Incident Management
Tracks active, acknowledged, and resolved outages with duration, MTTR, and MTBF metrics.
![Incident Management](docs/screenshots/incidents.png)

### Alert Centre
Centralizes deduplicated reliability and security alerts with severity filtering and acknowledgement/resolution controls.
![Alert Centre](docs/screenshots/alerts.png)

### Dataset Quality & Management
Audits missing-value percentages, duplicate checks, historical span, and backend ML readiness gates.
![Dataset Quality](docs/screenshots/dataset_quality.png)

### Local AI Assistant
Provides grounded natural-language telemetry diagnostics via local Ollama with live model status and deterministic fallback.
![Local AI Assistant](docs/screenshots/ai_assistant.png)

### Data Retention, Reports & Exports
Supports filtered telemetry summaries, formula-safe CSV exports, and safe historical archival controls.
![Data Retention and Reports](docs/screenshots/data_retention.png)

---

## 7. Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| **Web Framework** | FastAPI | REST API, validation (Pydantic), static/SPA serving |
| **ASGI Server** | Uvicorn | High-performance local HTTP server |
| **HTTP & External APIs** | HTTPX | External adapter requests & Ollama client calls |
| **DNS Resolution** | dnspython + `socket` | A/AAAA/MX/NS inspection and pinned-IP resolution |
| **Database** | SQLite (WAL mode) | ACID storage for targets, checks, incidents, alerts |
| **Data & Backend ML** | Pandas, NumPy, Scikit-learn, joblib | Dataset quality, Isolation Forest & benchmark pipelines |
| **Frontend** | HTML5, CSS3, Vanilla ES Modules | Responsive dark dashboard and SVG charts |
| **Local AI** | Ollama (`/api/tags`, `/api/chat`) | Local LLM telemetry Q&A with deterministic fallback |

---

## 8. Database and Data Management

- **SQLite WAL Mode:** Configured with `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, and `PRAGMA foreign_keys=ON` for safe concurrent reads and scheduler writes.
- **Schema Versioning:** Managed by [websentinel/migrations.py](websentinel/migrations.py) (currently Schema v4 across 11 core tables plus `schema_migrations`).
- **Data Provenance:** Local probe rows (`checks`) are strictly separated from external vantage-point observations (`network_measurements`) and from the external NAB benchmark dataset (`data/external/nab/`). Unavailable metrics are stored as `NULL`, never `0`.
- **Retention & Archival:** No automatic deletion is enabled by default. Manual pruning via `POST /api/v2/dataset/prune` exports older rows to compressed `.jsonl.gz` files in `archives/` prior to removal.
- **Integrity:** Verified with `PRAGMA integrity_check = ok` and `PRAGMA foreign_key_check = []`.

---

## 9. Security

WebSentinel 2.0 implements defense-in-depth protections for user-submitted URLs and exports ([docs/SECURITY.md](docs/SECURITY.md)):

- **Scheme & Port Restrictions:** Allows only `http` and `https` on configured ports (`80`, `443` by default) and rejects embedded `user:pass@` credentials.
- **SSRF & Private IP Blocking:** Blocks loopback (`127.0.0.0/8`, `::1`), RFC 1918 private networks, link-local / cloud metadata (`169.254.169.254`), multicast, and reserved IP ranges when `WEBSENTINEL_ALLOW_PRIVATE_TARGETS=false`.
- **DNS Pinning & Redirect Validation:** Connects directly to SSRF-validated resolved IPs and re-validates every redirect destination up to `max_redirects = 5`.
- **Resource Caps:** Enforces HTTP timeouts (`10s`), TLS timeouts (`5s`), max response reads (`1 MiB`), and bounded worker concurrency (`6` workers).
- **Secret Hygiene & CSV Safety:** Reads SMTP/webhook secrets from environment variables only (masked in API responses) and neutralizes CSV formula injection characters (`=`, `+`, `-`, `@`).

*Disclaimer: External black-box HTTP/TLS probing inspects publicly observable behavior only and cannot detect internal server vulnerabilities or replace dedicated security auditing.*

---

## 10. Installation and Setup (Windows)

### Prerequisites
- Python 3.11 or higher
- Git
- Optional: [Ollama](https://ollama.com/) installed locally for AI Assistant inference

### Steps

```powershell
# 1. Clone the repository
git clone https://github.com/RoshanLourdhu/Websentinel.git
cd Websentinel

# 2. Create and activate a Python virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt

# 4. Start the FastAPI / Uvicorn server
python app.py
```

Open `http://127.0.0.1:8767` in your browser (or launch via `START_WINDOWS.bat`).

---

## 11. Configuration

All optional integrations are configured via environment variables (never hardcoded or committed):

| Integration | Environment Variables | Notes |
|---|---|---|
| **Core Server** | `WEBSENTINEL_HOST`, `WEBSENTINEL_PORT`, `WEBSENTINEL_DB_PATH`, `WEBSENTINEL_INTERVAL_SEC` | Defaults to `127.0.0.1:8767` and `./sentinel.db` |
| **Ollama AI** | `OLLAMA_URL` / UI Settings (`http://127.0.0.1:11434`) | Pull a model locally (e.g., `ollama pull llama3:latest`) |
| **SMTP Email** | `WEBSENTINEL_SMTP_HOST`, `WEBSENTINEL_SMTP_PORT`, `WEBSENTINEL_SMTP_FROM`, `WEBSENTINEL_SMTP_TO`, `WEBSENTINEL_SMTP_USER`, `WEBSENTINEL_SMTP_PASSWORD` | Password is never returned by API endpoints |
| **Webhooks** | `WEBSENTINEL_WEBHOOK_SECRET` | Optional HMAC-SHA256 signature header |
| **CrUX** | `WEBSENTINEL_CRUX_API_KEY` | Optional Google Chrome UX Report API key |
| **HTTP Archive** | `WEBSENTINEL_HAR_ENDPOINT` | Optional HTTP Archive query endpoint |

---

## 12. Testing

Run the full automated unit and integration test suite:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Latest verified run: **50/50 tests passing** (`OK`), covering URL/SSRF validation, prober decomposition, redirect handling, incident/alert lifecycles, SMTP/webhook error handling, dataset readiness, NAB benchmark evaluation, Ollama fallback, migrations, archival, and scheduler `/healthz` reporting.

---

## 13. Project Limitations

- **Telemetry ML Readiness Gate:** WebSentinel-specific Isolation Forest and forecasting models require at least 7 distinct observation days in `sentinel.db` before training is enabled (`insufficient_data` until then).
- **External Benchmark Isolation:** The NAB Isolation Forest benchmark (`EXTERNAL_BENCHMARK_MODEL`) is an experimental demonstration trained on AWS CloudWatch ELB traffic; it has modest holdout recall/F1 and **does not** predict WebSentinel website outages.
- **SMTP Notifications:** Email alerts remain inactive (`Not Configured`) until valid `WEBSENTINEL_SMTP_*` environment variables are provided.
- **External Data Sources:** CrUX and HTTP Archive require external API configuration; public RIPE Atlas queries depend on whether public measurements exist for a target hostname.
- **Local AI:** Ollama inference requires a running local Ollama service with an installed model; otherwise, responses use the deterministic telemetry fallback.

---

## 14. Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Data Provenance](docs/DATA_PROVENANCE.md)
- [Data Retention](docs/DATA_RETENTION.md)
- [ML Methodology](docs/ML_METHODOLOGY.md)
- [Dataset Sources](docs/DATASET_SOURCES.md)
- [Ollama Setup](docs/OLLAMA_SETUP.md)
- [Security](docs/SECURITY.md)
- [API Reference](docs/API_REFERENCE.md)

---

## 15. Future Improvements

- Multi-region remote probe agents for distributed availability consensus.
- Automated background retention archival scheduling with configurable cold storage targets.
- Supervised outage classification once sufficient labeled WebSentinel incident history accumulates.
- Additional notification providers (Slack, Microsoft Teams, Discord, PagerDuty).

---

## 16. Author and Repository

- **Author:** Roshan Lourdhu
- **GitHub Repository:** https://github.com/RoshanLourdhu/Websentinel
- **License:** MIT License ([LICENSE](LICENSE)) — bundled external NAB dataset in `data/external/nab/` is governed by its original AGPLv3 license ([manifest.json](data/external/nab/manifest.json)).

---

## 17. Cloud Deployment (Render Free + Neon PostgreSQL)

- **Public Demo URL:** [https://websentinel.onrender.com](https://websentinel.onrender.com) (see [RENDER_DEPLOYMENT.md](RENDER_DEPLOYMENT.md) and [FACULTY_DEMO_GUIDE.md](FACULTY_DEMO_GUIDE.md))
- **Technology Architecture:** FastAPI + Uvicorn (`workers=1`) with dual-database backend ([DATABASE_BACKEND_ARCHITECTURE.md](DATABASE_BACKEND_ARCHITECTURE.md)):
  - **Local Development:** SQLite (`sentinel.db`, WAL mode) when `DATABASE_URL` is unset (`python -m websentinel.server`).
  - **Cloud Deployment:** Neon PostgreSQL Free via `psycopg` 3 + `psycopg_pool` when `DATABASE_URL` (`?sslmode=require`) is configured.
- **Data Migration:** Use [scripts/migrate_sqlite_to_postgres.py](scripts/migrate_sqlite_to_postgres.py) (opens `sentinel.db` in read-only URI mode) to migrate historical targets, checks, incidents, alerts, and settings to Neon before launching Render.
- **Public Demo Security:** `WEBSENTINEL_READ_ONLY_DEMO=true` blocks administrative mutations (`HTTP 403` without `X-Admin-Token` matching `WEBSENTINEL_ADMIN_TOKEN`), and `WEBSENTINEL_ALLOW_PRIVATE_TARGETS=false` enforces SSRF and private-IP protections.
- **Known Free-Tier Limitations:** Render Free spins down after 15 minutes of HTTP inactivity (~30–60s cold start, pausing `SweepScheduler` during sleep); Neon Free caps storage at 1 GB and compute at 100 CU-hours/month.
