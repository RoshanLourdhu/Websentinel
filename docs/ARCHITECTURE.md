# WebSentinel 2.0 Architecture

WebSentinel 2.0 is a modular FastAPI + SQLite + vanilla JS observability platform for website availability, DNS/TCP/TLS/HTTP timing, SSL certificate monitoring, incident & alert management, dataset quality assessment, external benchmark ML, and grounded local Ollama AI diagnostics.

## System Topology

```mermaid
flowchart TB
    UI["Frontend SPA (index.html + static/js/app.js + static/css/styles.css)"]
    API["FastAPI Application (websentinel/server.py)"]
    SCHED["Background Scheduler (websentinel/scheduler.py)"]
    PROBER["SSRF-Safe Prober (websentinel/prober.py + websentinel/security.py)"]
    INC["Incident & Alert Engine (websentinel/incidents.py + websentinel/alerts.py)"]
    DB["SQLite WAL Database (sentinel.db via websentinel/storage.py)"]
    ML["WebSentinel ML (websentinel/ml.py) & NAB Benchmark (websentinel/benchmark_ml.py)"]
    EXT["External Adapters (websentinel/external.py: CrUX, RIPE Atlas, HTTP Archive, Tranco)"]
    AI["Local Ollama Assistant (websentinel/assistant.py -> 127.0.0.1:11434)"]

    UI <--> API
    SCHED --> PROBER
    PROBER --> INC
    API --> DB
    PROBER --> DB
    INC --> DB
    ML --> DB
    EXT --> DB
    AI --> DB
```

## Module Map

| Module | Responsibility |
|---|---|
| `app.py` | Entry point starting Uvicorn on `127.0.0.1:8767` |
| `websentinel/config.py` | Environment-driven `Settings` dataclass (`WEBSENTINEL_*`) |
| `websentinel/migrations.py` | Idempotent SQLite schema migrations (Schema v4, 11 tables) |
| `websentinel/storage.py` | WAL-mode SQLite connection management, CRUD, telemetry queries, archival/pruning |
| `websentinel/security.py` | URL normalization, SSRF/private-IP blocking, DNS pinning, redirect validation |
| `websentinel/prober.py` | High-resolution (`time.perf_counter()`) DNS, TCP, TLS, TTFB, HTTP & SSL measurement |
| `websentinel/scheduler.py` | Non-overlapping per-target interval scheduler |
| `websentinel/incidents.py` | Threshold-based incident creation, recovery, MTTR/MTBF calculation |
| `websentinel/alerts.py` | Alert rules, deduplication, cooldowns, SMTP/webhook notifications |
| `websentinel/analytics.py` | Latency percentiles (P50/P95/P99), uptime, CSV/summary exports |
| `websentinel/dataset.py` | Dataset quality, missing-value analysis, duplicate check, ML readiness gates |
| `websentinel/ml.py` | WebSentinel telemetry Isolation Forest & latency forecasting (gated by readiness) |
| `websentinel/benchmark_ml.py` | Separate `EXTERNAL_BENCHMARK_MODEL` trained on real-world NAB AWS ELB data |
| `websentinel/external.py` | Optional CrUX, RIPE Atlas, HTTP Archive, and Tranco Top Sites adapters |
| `websentinel/assistant.py` | Grounded Ollama `/api/chat` assistant with deterministic telemetry fallback |
| `websentinel/server.py` | FastAPI REST API + backward-compatible v1 endpoints |
