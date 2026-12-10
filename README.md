# WebSentinel 2.0

**WebSentinel 2.0** is an intelligent website reliability, performance analytics, network intelligence, dataset quality, and predictive monitoring platform built with **FastAPI**, **SQLite (WAL mode)**, **Scikit-learn**, **Pandas**, and **local Ollama LLM** diagnostics.

> **Data Integrity Commitment:** WebSentinel 2.0 enforces a strict **NO FABRICATED DATA** policy. All live monitoring metrics come from real HTTP/HTTPS/DNS/TCP/TLS probes, unavailable values remain `NULL`, and the external NAB benchmark ML demonstration is strictly isolated from live WebSentinel telemetry.

---

## 1. Overview & Key Capabilities

- **Website Management & SSRF-Safe Onboarding:** URL normalization, duplicate detection, DNS pinning, redirect hop validation, and private/loopback/metadata IP blocking.
- **High-Resolution Monitoring Engine:** Independent per-target probes using `time.perf_counter()` measuring DNS resolution, TCP connect, TLS handshake, TTFB, total response time, response size, redirect count, and SSL certificate expiry.
- **Initial Website Assessment:** On-demand technical inspection covering HTTP status, redirect chain, TLS protocol/issuer, and security header observations.
- **Performance & Network Analytics:** P50/P95/P99 latency percentiles, uptime percentages, status distributions, and time-series charts.
- **Incident & Alert Lifecycle:** Configurable failure thresholds, deduplicated `open` / `acknowledged` / `resolved` incidents, MTTR/MTBF metrics, alert rules, cooldowns, and SMTP/webhook notifications.
- **Dataset Quality & Archival:** Missing-value analysis, duplicate timestamp checks, ML readiness gating, and compressed `.jsonl.gz` archival before manual pruning.
- **Dual-Track Machine Learning:**
  - **WebSentinel Telemetry Models:** Isolation Forest & linear latency forecasting (honestly gated at `insufficient_data` until >= 7 observation days are collected).
  - **External Benchmark Model (`EXTERNAL_BENCHMARK_MODEL`):** Isolation Forest trained on real-world Numenta Anomaly Benchmark (NAB) AWS CloudWatch ELB traffic with strict chronological 70/30 evaluation.
- **Grounded Local AI Assistant:** Local Ollama (`/api/chat`) diagnostics backed by structured read-only SQLite telemetry context, live `/api/tags` model discovery, and deterministic fallback labeling.

---

## 2. System Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full Mermaid topology and module breakdown.

```
WebSentinel/
├── app.py                     # Uvicorn entry point (127.0.0.1:8767)
├── index.html                 # Single-page dark observability dashboard
├── requirements.txt           # Pinned Python dependencies
├── static/
│   ├── css/styles.css         # Responsive dark SaaS styling & scrollable sidebar
│   └── js/                    # Modular vanilla ES modules (app.js, charts.js)
├── websentinel/
│   ├── config.py              # WEBSENTINEL_* environment settings
│   ├── migrations.py          # Schema v4 SQLite migrations
│   ├── storage.py             # WAL-mode SQLite data access & archival
│   ├── security.py            # URL normalization & SSRF protection
│   ├── prober.py              # High-resolution DNS/TCP/TLS/HTTP/SSL prober
│   ├── scheduler.py           # Non-overlapping per-target scheduler
│   ├── incidents.py           # Incident detection, recovery, MTTR/MTBF
│   ├── alerts.py              # Alert rules, cooldowns, SMTP/webhook dispatch
│   ├── analytics.py           # Percentiles, uptime & CSV-safe exports
│   ├── dataset.py             # Data quality, readiness gates & retention
│   ├── ml.py                  # WebSentinel telemetry ML (readiness-gated)
│   ├── benchmark_ml.py        # Separate NAB Isolation Forest benchmark
│   ├── external.py            # CrUX, RIPE Atlas, HTTP Archive & Tranco adapters
│   ├── assistant.py           # Grounded Ollama /api/chat & deterministic fallback
│   └── server.py              # FastAPI REST API + v1 compatibility routes
├── data/external/nab/         # Official NAB realAWSCloudwatch CSV + windows + license
├── models/                    # Persisted benchmark model & evaluation metadata
├── docs/                      # Technical documentation & live screenshots
└── tests/                     # Automated unit, integration & security tests
```

---

## 3. Screenshots (Live Application)

### Overview Dashboard
![Overview Dashboard](docs/screenshots/dashboard.png)

### Website Management & Domain Authenticity
![Website Management](docs/screenshots/website_management.png)
![Initial Website Assessment](docs/screenshots/website_authenticity.png)

### Performance, Network & SSL Security
![Performance Analytics](docs/screenshots/performance.png)
![Network Intelligence](docs/screenshots/network.png)
![SSL Security Centre](docs/screenshots/ssl_security.png)

### Incidents & Alerts
![Incident Management](docs/screenshots/incidents.png)
![Alert Centre](docs/screenshots/alerts.png)

### Dataset Quality, Retention & Machine Learning
![Dataset Quality](docs/screenshots/dataset_quality.png)
![ML Insights](docs/screenshots/ml_evaluation.png)
![External Benchmark Model](docs/screenshots/external_benchmark.png)
![Reports & Exports](docs/screenshots/data_retention.png)

### Local AI Assistant
![Local AI Assistant](docs/screenshots/ai_assistant.png)

---

## 4. Quick Start

### Prerequisites
- Python 3.11+
- Optional: [Ollama](https://ollama.com/) running locally on `http://127.0.0.1:11434` (e.g., `ollama pull llama3:latest`)

### Installation & Launch
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```
Open `http://127.0.0.1:8767` in your browser (or run `START_WINDOWS.bat`).

---

## 5. Configuration (`WEBSENTINEL_*`)

| Variable | Default | Purpose |
|---|---|---|
| `WEBSENTINEL_HOST` | `127.0.0.1` | Bind host |
| `WEBSENTINEL_PORT` | `8767` | Bind port |
| `WEBSENTINEL_DB_PATH` | `./sentinel.db` | SQLite database path |
| `WEBSENTINEL_INTERVAL_SEC` | `300` | Default check interval (min 60s) |
| `WEBSENTINEL_HTTP_TIMEOUT_SEC` | `10` | HTTP timeout (1-30s) |
| `WEBSENTINEL_TLS_TIMEOUT_SEC` | `5` | TLS handshake timeout (1-15s) |
| `WEBSENTINEL_MAX_WORKERS` | `6` | Concurrent probe workers (1-10) |
| `WEBSENTINEL_ALLOW_PRIVATE_TARGETS` | `false` | Keep `false` to enforce SSRF protection |

---

## 6. Data Authenticity, Storage & Retention

- **Primary Database:** SQLite (`sentinel.db`) in WAL mode with foreign keys enabled (Schema v4).
- **No Automatic Deletion:** Historical checks are retained indefinitely by default so ML datasets are never silently destroyed.
- **Safe Manual Archival:** `POST /api/v2/dataset/prune` exports old checks to gzipped JSONL (`archives/`) prior to deletion.
- **Details:** [docs/DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md) | [docs/DATA_RETENTION.md](docs/DATA_RETENTION.md)

---

## 7. Machine Learning & External NAB Benchmark (Backend API)

> **UI Note:** Machine learning capabilities (Isolation Forest, latency forecasting, NAB benchmark model, and all `/api/v2/ml/*` endpoints) remain fully implemented and available in the backend, but are not currently exposed as a standalone UI page.

### Honest WebSentinel Telemetry ML Status
WebSentinel's internal telemetry ML (`websentinel/ml.py`) enforces a strict readiness gate (`>= 7` distinct observation days). Until sufficient real monitoring history is collected, `/api/v2/ml/status` reports `insufficient_data` rather than training on sparse data.

### External Benchmark Model (`EXTERNAL_BENCHMARK_MODEL`)
To demonstrate a verified, reproducible Isolation Forest pipeline with ground-truth labels:
- **Official Source:** [Numenta Anomaly Benchmark (NAB)](https://github.com/numenta/NAB) (AGPLv3 — see `data/external/nab/NAB_LICENSE.md`)
- **Dataset File:** `realAWSCloudwatch/elb_request_count_8c0756.csv` (`4,032` rows, `0` missing values)
- **SHA-256:** `74c26574a01ca9fb89dddb5021e2e13c3a93eb25dc640438a9acb1ceb00f1021`
- **Chronological Split:** 70% train (`2,822` rows) / 30% holdout (`1,210` rows, `201` positive anomaly-window labels)
- **Evaluated Holdout Metrics:** Precision `0.3867`, Recall `0.1443`, F1 `0.2101` (`TN=963, FP=46, FN=172, TP=29`)
- **Details:** [docs/ML_METHODOLOGY.md](docs/ML_METHODOLOGY.md) | [docs/DATASET_SOURCES.md](docs/DATASET_SOURCES.md)

---

## 8. Security & API Reference

- **SSRF & Input Validation:** Blocks loopback, private, link-local, and cloud metadata IPs; pins resolved DNS IPs; validates every redirect hop; neutralizes CSV formula injection. See [docs/SECURITY.md](docs/SECURITY.md).
- **Local Ollama Assistant:** Uses `/api/tags` discovery and `/api/chat` (`stream: false`) with read-only telemetry context and explicit `mode` provenance. See [docs/OLLAMA_SETUP.md](docs/OLLAMA_SETUP.md).
- **REST API:** Complete endpoint list in [docs/API_REFERENCE.md](docs/API_REFERENCE.md).

---

## 9. Running Automated Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## 10. License

WebSentinel 2.0 application code is licensed under the **MIT License** ([LICENSE](LICENSE)). The bundled external NAB benchmark dataset in `data/external/nab/` is governed by its original **AGPLv3** license ([data/external/nab/NAB_LICENSE.md](data/external/nab/NAB_LICENSE.md)).
