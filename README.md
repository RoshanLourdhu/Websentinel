# WebSentinel 2.0

An interactive **Website Reliability, Performance Analytics, and Network Intelligence Platform** built with Python, FastAPI, SQLite (WAL mode), and a dark-theme modular ES-module web console.

## Key Features (Phase 1 + Phase 2 Implemented)

- **Website Management & SSRF Security** — Add, edit, pause, resume, search, and delete monitored websites (`/api/v2/targets`) with strict URL validation, private/loopback/link-local/cloud-metadata IP blocking, DNS rebinding protection (pinned-IP connections), port allowlisting (`80`, `443`), redirect hop validation, and response-size caps.
- **Decomposed Monitoring Engine** — Interval-aware concurrent prober measuring `dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`, `resolved_ip`, `status_code`, `redirect_count`, `response_bytes`, `tls_issuer`, `tls_days_remaining`, `tls_protocol`, `tls_cipher`, and categorized `error_type`.
- **Initial Website Assessment** — On-demand technical assessment (`/api/v2/targets/{id}/assess`) capturing DNS `A`/`AAAA` records, network timings, SSL certificate details, HTTP headers, and neutral security header observations (`target_assessments` table).
- **Incident Lifecycle Management** — Automatic failure-threshold incident creation, duplicate suppression during ongoing outages, automatic recovery resolution with downtime calculation, manual `acknowledge`/`resolve` actions, and MTTR/MTBF metrics (`/api/v2/incidents`).
- **Interactive 9-View Dark SaaS Dashboard** — Overview, Website Management, Initial Assessment, Website Intelligence, Performance Analytics (`P50`/`P95`/`P99`, status distribution, website comparison), Network Intelligence, Incident Management, Security Centre, and Reports & CSV Exports (with CSV formula-injection protection).
- **Backward Compatibility** — Preserves `/`, `/api`, `/check`, `/report.csv`, `START_WINDOWS.bat`, and migrates legacy WebSentinel 1.0 `sentinel.db` records with automatic `.bak` backups.

## Requirements

- **Python 3.10+** (tested on Python 3.11.9)
- Dependencies in `requirements.txt`: `fastapi`, `uvicorn`, `httpx`, `pandas`, `scikit-learn`, `joblib`

## Installation & Quick Start

1. **Create and activate a virtual environment:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. **Start WebSentinel:**
   - **Windows:** Double-click `START_WINDOWS.bat` (automatically uses `.venv\Scripts\python.exe` if present) or run:
     ```powershell
     .\.venv\Scripts\python.exe app.py
     ```
   - **macOS / Linux:**
     ```bash
     python3 app.py
     ```

3. **Open the dashboard:**
   Navigate to `http://127.0.0.1:8767`. Press `Ctrl+C` in the terminal to stop.

## Project Structure

```text
WebSentinel/
├── app.py                              # Thin Uvicorn/FastAPI entrypoint
├── index.html                          # Multi-view dark SaaS dashboard shell
├── START_WINDOWS.bat                   # Windows launcher (.venv-aware)
├── requirements.txt                    # fastapi, uvicorn, httpx
├── websentinel/
│   ├── config.py                       # Settings & DEFAULT_SITES
│   ├── security.py                     # URL validation, SSRF protection, pinned-IP fetch
│   ├── storage.py                      # SQLite WAL connection manager & repositories
│   ├── migrations.py                   # 7-table DDL, user_version=2, v1->v2 migration
│   ├── prober.py                       # Decomposed DNS/TCP/TLS/HTTP prober
│   ├── assessor.py                     # Initial website technical assessment engine
│   ├── incidents.py                    # Incident lifecycle & MTTR/MTBF metrics
│   ├── analytics.py                    # Dashboard, performance, network, security, reports
│   ├── scheduler.py                    # Interval-aware concurrent sweep scheduler
│   └── server.py                       # FastAPI app & v1/v2 REST endpoints
├── static/
│   ├── css/app.css                     # Responsive dark SaaS theme
│   └── js/
│       ├── charts.js                   # Zero-dependency responsive SVG charts
│       └── app.js                      # 9-view interactive frontend controller
└── tests/                              # Automated unit & API integration tests
```

## Documentation

- [ALERTING_GUIDE.md](ALERTING_GUIDE.md) — Alert rules, deduplication, Email/Webhook notifications
- [DATASET_DOCUMENTATION.md](DATASET_DOCUMENTATION.md) — Primary dataset, readiness gates, RIPE Atlas & HTTP Archive
- [ML_MODEL_DOCUMENTATION.md](ML_MODEL_DOCUMENTATION.md) — Isolation Forest anomaly detection & latency forecasting
- [AI_ASSISTANT_DOCUMENTATION.md](AI_ASSISTANT_DOCUMENTATION.md) — Grounded local AI assistant & optional Ollama integration

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Known Limitations

- **External-only visibility:** Measurements reflect reachability and timings from the host machine; internal server metrics (CPU, RAM, DB latency) cannot be obtained from a URL alone.
- **DNS MX/NS:** Standard-library `socket.getaddrinfo` resolves `A` and `AAAA` records; `MX`/`NS` lookup is deferred until an optional DNS library (`dnspython`) is added.
- **Deferred Features:** RIPE Atlas, HTTP Archive benchmarks, Isolation Forest anomaly detection, time-series forecasting, Random Forest classification, and AI Website Assistant are planned for Phases 5–7.

## License

MIT License — see [LICENSE](LICENSE).
