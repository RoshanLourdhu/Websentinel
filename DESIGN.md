# WebSentinel 2.0 — Proposed System Design

> **Document Status:** Updated Post-Phase 2 Implementation (Phases 1 & 2 implemented; Phases 3–7 remain proposed).  
> **Scope:** Upgrades **WebSentinel 1.0** into **WebSentinel 2.0**, an advanced Website Reliability and Predictive Monitoring Platform. Phase 1 (modular FastAPI + SQLite WAL 7-table DB + v1 migration) and Phase 2 (SSRF protection, Target CRUD, decomposed prober, initial assessment, incident lifecycle, performance/network/security/reports APIs, and 9-view dark SaaS UI) are complete. External datasets (RIPE Atlas, HTTP Archive), alert dispatchers, and ML pipelines remain proposed for future phases.

---

## Existing Baseline vs. Proposed Functionality

| Capability | WebSentinel 1.0 (Existing) | WebSentinel 2.0 (Proposed) |
| :--- | :--- | :--- |
| **Application Structure** | Single-file `app.py` (64 lines) + single-file `index.html` | Modular Python package (`config`, `storage`, `prober`, `analytics`, `ml`, `api`, `alerts`) + multi-view frontend |
| **Targets** | Hardcoded `SITES` list (12 URLs) in `app.py` | Dynamic `targets` table with CRUD API, custom intervals, HTTP methods, and expected status/body assertions |
| **Probing** | Total HTTP `ms` to headers + independent port-443 `tls_days` | Decomposed timings (`dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`), confirmation retries, TLS cipher/issuer inspection |
| **Database** | Single denormalized `checks` table in `sentinel.db` | Normalized SQLite schema (`targets`, `checks`, `incidents`, `alerts`, `network_measurements`, `model_predictions`) with WAL mode |
| **External Datasets** | None | Optional ingestion of **RIPE Atlas** (global network measurements) and **HTTP Archive** (web performance baselines) |
| **Analytics & ML** | Heuristic leaderboard score + UTC hour averages | Isolation Forest anomaly detection, time-series latency forecasting, and Random Forest classification (when labeled data exists) |
| **Alerting** | Passive UI badge for TLS `< 30` days & incident-start list | Rule-based + ML-triggered alerts (`alerts` table) with webhook/email dispatch and deduplication |
| **Dashboard** | Single-page grid, hourly bars, incident starts, leaderboard | 9-view operations console (Overview, Website Management, Live Monitoring, Performance Analytics, Network Intelligence, AI Insights, Incident Management, Security Centre, Reports) |

---

## 1. System Architecture

### 1.1 Overall System Architecture

```mermaid
flowchart TD
    UI["WebSentinel 2.0 Frontend (9-View SPA)"] -->|"HTTP/JSON REST API"| API["API Server Layer (app/server.py)"]
    API -->|"Read / Write"| DB[("SQLite Database - WAL Mode")]
    
    SCHED["Scheduler & Job Runner"] -->|"Triggers Sweeps"| PROBER["Monitoring Engine (Prober)"]
    PROBER -->|"HTTP/S + DNS + TCP + TLS"| TARGETS["Monitored Websites"]
    PROBER -->|"Raw Check & Network Metrics"| DB
    
    EXT_RIPE["RIPE Atlas API / Dumps"] -->|"Scheduled Ingestion"| INGEST["External Dataset ETL"]
    EXT_HAR["HTTP Archive (BigQuery / Parquet)"] -->|"Periodic Baseline Sync"| INGEST
    INGEST -->|"Normalized Baselines"| DB
    
    DB -->|"Feature Extraction"| ML_PIPE["ML Pipeline (Train & Predict)"]
    ML_PIPE -->|"Isolation Forest / Forecasting / RF"| DB
    
    PROBER -->|"Failure / Threshold Events"| ALERT_ENG["Alert & Incident Engine"]
    ML_PIPE -->|"Anomaly / Degradation Signals"| ALERT_ENG
    ALERT_ENG -->|"Incident Lifecycle & Alerts"| DB
    ALERT_ENG -->|"Webhooks / Email"| NOTIFY["External Notification Channels"]
```

### 1.2 Frontend, Backend, and Database Architecture

- **Frontend Layer (Proposed):**
  - Multi-view Single-Page Application (HTML/CSS/ES modules) communicating with the backend via versioned REST endpoints (`/api/v2/...`).
  - Retains zero-build-step compatibility (plain ES modules + lightweight charting via Canvas/SVG) or optional bundled assets.
  - Polls `/api/v2/overview` and `/api/v2/live` at configurable intervals, with incremental DOM updates instead of full `innerHTML` replacement.
- **Backend Layer (Proposed Modular Structure):**
  - `websentinel/config.py`: Environment/JSON configuration (bind host/port, DB path, retention policy, ML intervals, alert webhooks).
  - `websentinel/storage.py`: Thread-safe SQLite connection manager (explicit close, `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`), migrations, and repository queries.
  - `websentinel/prober.py`: Async/concurrent probe engine (`ThreadPoolExecutor` or `asyncio`) with decomposed network timing and TLS inspection.
  - `websentinel/incidents.py`: State machine managing incident open/resolve transitions, confirmation retries, and alert deduplication.
  - `websentinel/ingestion.py`: ETL adapters for RIPE Atlas and HTTP Archive datasets.
  - `websentinel/ml/`: Feature engineering, Isolation Forest anomaly detector, time-series forecaster, and optional Random Forest classifier.
  - `websentinel/server.py`: HTTP router serving static assets and `/api/v2/*` JSON/CSV endpoints (preserving `/` and `/report.csv` compatibility).
- **Database Layer (Proposed):**
  - SQLite with WAL (`Write-Ahead Logging`) to allow concurrent reads from the API server while the prober, ETL, and ML jobs write.
  - Indexed time-series queries and automated retention/rollup jobs to bound database growth.

### 1.3 Monitoring Engine Architecture

```mermaid
flowchart LR
    T["Target Config"] -->|"1. DNS Resolve"| DNS["DNS Timer (dns_ms)"]
    DNS -->|"2. TCP Connect"| TCP["TCP Timer (tcp_ms)"]
    TCP -->|"3. TLS Handshake"| TLS["TLS Inspector (tls_ms, tls_days, cipher)"]
    TLS -->|"4. HTTP Request"| HTTP["HTTP Client (ttfb_ms, total_ms, status, bytes)"]
    HTTP -->|"Pass / Fail"| RETRY{"Failed & Retries Left?"}
    RETRY -->|"Yes (Confirm)"| DNS
    RETRY -->|"No (Final)"| STORE["Persist to checks & network_measurements"]
    STORE -->|"Evaluate"| INC["Incident & Alert Engine"]
```

- **Existing (1.0):** `probe(site)` in `app.py` runs `urllib.request.urlopen()` for HTTP status + total `ms`, and a separate `socket.create_connection((host, 443))` for `tls_days`.
- **Proposed (2.0):** Single coordinated probe lifecycle capturing `dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`, `redirect_count`, `response_bytes`, `tls_issuer`, `tls_protocol`, and `tls_days`, plus configurable confirmation retries (`retry_count`) before opening an incident.

### 1.4 External Dataset & Machine Learning Integration

- **External Datasets:** Ingested out-of-band on a configurable schedule (e.g., daily/weekly) into `network_measurements` and baseline reference tables, enriching local observations with global context.
- **Machine Learning Integration:**
  - **Offline/Scheduled Training:** Periodic batch job reads historical `checks` and `network_measurements`, computes engineered features, fits models, and serializes artifacts (e.g., `models/*.pkl` or `joblib`).
  - **Near-Real-Time Inference:** After each sweep (or every $N$ minutes), the inference job scores recent checks and writes anomaly scores, forecasted latency/uptime, and predicted failure risk into `model_predictions`.

---

## 2. Dataset Design

### 2.1 Primary Monitoring Dataset Schema

Each completed probe produces a primary observation record combining HTTP, timing, and TLS attributes:

| Feature Group | Fields | Source |
| :--- | :--- | :--- |
| **Identity & Time** | `target_id`, `checked_at` (UTC ISO-8601) | Scheduler / Target config |
| **HTTP Outcome** | `status_code`, `is_up` (0/1), `error_type`, `error_message`, `redirect_count`, `response_bytes` | HTTP Prober |
| **Decomposed Latency** | `dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms` | Probe Timers |
| **TLS Security** | `tls_days_remaining`, `tls_protocol`, `tls_cipher`, `tls_valid` (0/1) | TLS Inspector |

### 2.2 RIPE Atlas Integration (Proposed)

- **Purpose:** Compare local machine latency/reachability against global vantage points to distinguish *local ISP/host issues* from *target-side or regional outages*.
- **Data Source:** RIPE Atlas REST API (`/api/v2/measurements/`) and public measurement results (HTTP/ping/traceroute/DNS measurements targeting matching hostnames or ASNs).
- **Extracted Fields:** `probe_id`, `probe_country`, `probe_asn`, `rtt_min_ms`, `rtt_avg_ms`, `rtt_max_ms`, `packet_loss_pct`, `hop_count`, `measured_at`.
- **Storage:** Persisted in `network_measurements` with `source = 'ripe_atlas'`.

### 2.3 HTTP Archive Integration (Proposed)

- **Purpose:** Provide industry-wide web performance and protocol adoption benchmarks (e.g., median TTFB, page weight, HTTPS/TLS 1.3 adoption) for comparative analytics in **Performance Analytics** and **Reports**.
- **Data Source:** Periodic sync of aggregated summary tables from HTTP Archive (monthly CrUX/HTTP Archive summary exports in JSON/CSV/Parquet).
- **Extracted Fields:** `category` / `origin_rank_bucket`, `p50_ttfb_ms`, `p90_ttfb_ms`, `p50_bytes`, `tls13_pct`, `snapshot_month`.
- **Storage:** Stored as reference baseline rows in `network_measurements` (`source = 'http_archive'`) or a dedicated baseline cache.

### 2.4 Data Ingestion and Preprocessing Flow

```mermaid
flowchart LR
    RAW_LOCAL["Local Probe Output"] --> VALIDATE["Schema & Type Validation"]
    RAW_RIPE["RIPE Atlas JSON"] --> ADAPTER_R["RIPE Adapter"] --> VALIDATE
    RAW_HAR["HTTP Archive Summary"] --> ADAPTER_H["HAR Adapter"] --> VALIDATE
    VALIDATE --> CLEAN["Missing Value & Outlier Handling"]
    CLEAN --> DB_WRITE["Write Normalized Tables"]
    DB_WRITE --> FEAT["Feature Engineering Pipeline"]
    FEAT --> ML_DATA["Feature Matrix (Training / Inference)"]
```

- **Preprocessing Rules:**
  - Normalize all timestamps to UTC.
  - Impute missing sub-timings (e.g., `dns_ms` on connection failure) with sentinel/null flags rather than `0` so latency distributions are not skewed.
  - Cap/flag extreme timeout spikes (`total_ms >= timeout_ms`) separately from valid slow responses.

### 2.5 Feature Engineering Requirements

| Feature Name | Formula / Definition | Purpose |
| :--- | :--- | :--- |
| `hour_sin`, `hour_cos` | Cyclical encoding of UTC hour (`sin(2π·h/24)`, `cos(2π·h/24)`) | Captures diurnal traffic/latency patterns |
| `dow_sin`, `dow_cos` | Cyclical encoding of day of week (0–6) | Captures weekday vs. weekend load |
| `rolling_ms_mean_1h`, `_24h` | Rolling mean of `total_ms` over 1h and 24h (successful checks) | Short-term vs. baseline latency |
| `rolling_ms_std_24h` | Rolling standard deviation of `total_ms` over 24h | Volatility / jitter indicator |
| `latency_zscore` | `(total_ms - rolling_ms_mean_24h) / rolling_ms_std_24h` | Normalized latency spike signal |
| `ttfb_ratio` | `ttfb_ms / total_ms` | Server processing vs. network/transfer bottleneck |
| `failure_rate_1h`, `_24h` | `1 - AVG(is_up)` over 1h and 24h windows | Recent instability rate |
| `consecutive_failures` | Count of consecutive `is_up = 0` checks prior to current check | Outage persistence signal |
| `local_vs_global_ratio` | `local_total_ms / ripe_global_rtt_avg_ms` | Isolates local network degradation from target issues |

---

## 3. Database Design

All tables use **SQLite** with `PRAGMA foreign_keys = ON` and `PRAGMA journal_mode = WAL`.

### 3.1 Entity-Relationship Diagram

```mermaid
erDiagram
    targets ||--o{ checks : "has"
    targets ||--o{ incidents : "experiences"
    targets ||--o{ network_measurements : "benchmarked_by"
    targets ||--o{ model_predictions : "scored_in"
    incidents ||--o{ alerts : "triggers"
    targets ||--o{ alerts : "associated_with"
    checks ||--o| model_predictions : "evaluated_by"

    targets {
        INTEGER id PK
        TEXT name
        TEXT url UK
        TEXT method
        INTEGER interval_sec
        INTEGER timeout_sec
        INTEGER expected_status
        TEXT expected_keyword
        INTEGER retry_count
        INTEGER enabled
        TEXT created_at
        TEXT updated_at
    }

    checks {
        INTEGER id PK
        INTEGER target_id FK
        TEXT checked_at
        INTEGER status_code
        INTEGER is_up
        REAL dns_ms
        REAL tcp_ms
        REAL tls_ms
        REAL ttfb_ms
        REAL total_ms
        INTEGER redirect_count
        INTEGER response_bytes
        INTEGER tls_days_remaining
        TEXT tls_protocol
        TEXT tls_cipher
        TEXT error_type
        TEXT error_message
    }

    incidents {
        INTEGER id PK
        INTEGER target_id FK
        TEXT status
        TEXT severity
        TEXT started_at
        TEXT resolved_at
        INTEGER duration_sec
        INTEGER trigger_check_id FK
        TEXT summary
        TEXT root_cause_hint
    }

    alerts {
        INTEGER id PK
        INTEGER target_id FK
        INTEGER incident_id FK
        TEXT alert_type
        TEXT severity
        TEXT channel
        TEXT message
        TEXT delivery_status
        TEXT created_at
        TEXT acknowledged_at
    }

    network_measurements {
        INTEGER id PK
        INTEGER target_id FK
        TEXT source
        TEXT vantage_point
        TEXT country_code
        INTEGER asn
        REAL rtt_min_ms
        REAL rtt_avg_ms
        REAL rtt_max_ms
        REAL packet_loss_pct
        REAL baseline_ttfb_ms
        TEXT measured_at
    }

    model_predictions {
        INTEGER id PK
        INTEGER target_id FK
        INTEGER check_id FK
        TEXT model_name
        TEXT model_version
        TEXT prediction_type
        REAL anomaly_score
        INTEGER is_anomaly
        REAL predicted_ms
        REAL failure_probability
        TEXT forecast_horizon
        TEXT predicted_at
    }
```

### 3.2 Table Specifications

1. **`targets`**
   - **PK:** `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
   - **Unique:** `url` (`TEXT NOT NULL UNIQUE`)
   - **Columns:** `name`, `url`, `method` (default `'GET'`), `interval_sec` (default `300`), `timeout_sec` (default `10`), `expected_status` (default `200`), `expected_keyword` (nullable), `retry_count` (default `1`), `enabled` (`0`/`1`), `created_at`, `updated_at`.
2. **`checks`**
   - **PK:** `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
   - **FK:** `target_id REFERENCES targets(id) ON DELETE CASCADE`
   - **Indexes:** `idx_checks_target_time(target_id, checked_at)`, `idx_checks_time(checked_at)`
   - **Columns:** `checked_at`, `status_code`, `is_up`, `dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`, `redirect_count`, `response_bytes`, `tls_days_remaining`, `tls_protocol`, `tls_cipher`, `error_type`, `error_message`.
3. **`incidents`**
   - **PK:** `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
   - **FKs:** `target_id REFERENCES targets(id) ON DELETE CASCADE`, `trigger_check_id REFERENCES checks(id) ON DELETE SET NULL`
   - **Columns:** `status` (`'open' | 'acknowledged' | 'resolved'`), `severity` (`'warning' | 'critical'`), `started_at`, `resolved_at` (nullable), `duration_sec` (computed on close), `summary`, `root_cause_hint`.
4. **`alerts`**
   - **PK:** `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
   - **FKs:** `target_id REFERENCES targets(id) ON DELETE CASCADE`, `incident_id REFERENCES incidents(id) ON DELETE SET NULL`
   - **Columns:** `alert_type` (`'outage' | 'tls_expiry' | 'anomaly' | 'latency_sla'`), `severity`, `channel` (`'ui' | 'webhook' | 'email'`), `message`, `delivery_status` (`'pending' | 'sent' | 'failed'`), `created_at`, `acknowledged_at`.
5. **`network_measurements`**
   - **PK:** `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
   - **FK:** `target_id REFERENCES targets(id) ON DELETE CASCADE`
   - **Columns:** `source` (`'ripe_atlas' | 'http_archive'`), `vantage_point`, `country_code`, `asn`, `rtt_min_ms`, `rtt_avg_ms`, `rtt_max_ms`, `packet_loss_pct`, `baseline_ttfb_ms`, `measured_at`.
6. **`model_predictions`**
   - **PK:** `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
   - **FKs:** `target_id REFERENCES targets(id) ON DELETE CASCADE`, `check_id REFERENCES checks(id) ON DELETE SET NULL`
   - **Columns:** `model_name` (`'isolation_forest' | 'random_forest' | 'forecaster'`), `model_version`, `prediction_type` (`'anomaly' | 'risk' | 'latency_forecast'`), `anomaly_score`, `is_anomaly`, `predicted_ms`, `failure_probability`, `forecast_horizon`, `predicted_at`.

---

## 4. Machine Learning Design

> **Important:** No models are currently trained or evaluated; the pipelines below define the proposed architecture once sufficient historical telemetry is collected.

### 4.1 Isolation Forest Anomaly Detection Pipeline (Unsupervised)
- **Use Case:** Primary anomaly detector because monitoring begins with **unlabeled** check history.
- **Inputs:** `dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`, `latency_zscore`, `rolling_ms_std_24h`, `failure_rate_1h`, `hour_sin`, `hour_cos`.
- **Pipeline:** `SimpleImputer(strategy='median')` $\rightarrow$ `RobustScaler()` $\rightarrow$ `IsolationForest(contamination='auto', random_state=42)`.
- **Outputs:** Continuous `anomaly_score` and binary `is_anomaly` (`-1` mapped to `1`) stored in `model_predictions`.

### 4.2 Random Forest Classification Pipeline (Supervised — Conditional)
- **Use Case:** Predicts `failure_probability` / incident risk in the next $K$ intervals, **only activated once labeled incident/degradation history is available** (e.g., derived from confirmed `incidents` rows or operator-labeled anomalies).
- **Inputs:** Same engineered feature vector plus `consecutive_failures`, `tls_days_remaining`, `local_vs_global_ratio`.
- **Target Label:** Binary indicator: did an incident occur on `target_id` within the next $H$ minutes (e.g., 15 or 30 min)?
- **Class Imbalance Handling:** `class_weight='balanced'` in `RandomForestClassifier` + time-ordered train/test split (no random shuffling to prevent data leakage).

### 4.3 Time-Series Forecasting Pipeline
- **Use Case:** Forecasts short-horizon response latency (`predicted_ms` for +1h, +6h, +24h) per target to support capacity/SLA planning.
- **Candidate Approaches:**
  - Lightweight baseline: Seasonal Holt-Winters / EWMA (`statsmodels`) or lag-feature Gradient Boosting / Ridge Regression (`scikit-learn`) using past 24h lags + cyclical time features.
- **Outputs:** Predicted latency `predicted_ms` and `forecast_horizon` written to `model_predictions`.

### 4.4 Model Evaluation Strategy
- **Validation Protocol:** Time-series **walk-forward (expanding window) cross-validation**—never random $k$-fold—to prevent future-to-past leakage.
- **Metrics to Track (Once Evaluated):**
  - *Isolation Forest:* Anomaly rate stability, false-alarm rate against known healthy periods, and overlap recall with confirmed `incidents`.
  - *Random Forest (when labeled data exists):* Precision, Recall, F1-score, and PR-AUC (preferred over ROC-AUC under heavy class imbalance).
  - *Time-Series Forecasting:* MAE (ms), RMSE (ms), and MAPE (%) across forecast horizons.

### 4.5 Training and Prediction Workflow

```mermaid
sequenceDiagram
    participant DB as SQLite (checks & network_measurements)
    participant FE as Feature Engineering
    participant TR as Training Job (Scheduled)
    participant REG as Model Store (models/)
    participant INF as Inference Job (Post-Sweep)

    TR->>DB: Query historical window (e.g. 14-30 days)
    TR->>FE: Build engineered feature matrix
    FE-->>TR: Validated features
    TR->>TR: Walk-forward validation & fit models
    TR->>REG: Save versioned model artifacts + metadata

    INF->>DB: Query latest check + 24h rolling context
    INF->>FE: Compute live feature vector
    INF->>REG: Load active model version
    INF->>INF: Score anomaly / risk / forecast
    INF->>DB: Insert rows into model_predictions
```

---

## 5. Dashboard Design (Wireframes)

Global navigation shell: Left sidebar with the 9 views + top bar showing active sweep status, global time-range selector (`1h | 24h | 7d | 30d`), and `Run Sweep` button.

### 5.1 Overview
```text
+-----------------------------------------------------------------------+
| WEBSENTINEL 2.0   [Range: 24h v]   [Run Sweep]   Status: Operational  |
+--------------+--------------------------------------------------------+
| > Overview   | KPIs: [Targets: 12] [Up: 11] [Incidents: 1] [Anom: 2]  |
|   Websites   +--------------------------------------------------------+
|   Live Mon   | +------------------------+ +-------------------------+ |
|   Perf Anal  | | Global Uptime % Trend  | | Active Incidents (Open) | |
|   Net Intel  | | [Line/Area Chart]      | | - site-x: HTTP 503 (4m) | |
|   AI Insight | +------------------------+ +-------------------------+ |
|   Incidents  | +----------------------------------------------------+ |
|   Security   | | Reliability Leaderboard (Score, Uptime, P95, Risk) | |
|   Reports    | +----------------------------------------------------+ |
+--------------+--------------------------------------------------------+
```

### 5.2 Website Management
```text
+-----------------------------------------------------------------------+
| WEBSITE MANAGEMENT                              [+ Add Target]        |
+-----------------------------------------------------------------------+
| Search: [______________]   Filter: [All | Enabled | Paused]           |
+-----------------------------------------------------------------------+
| Name        | URL                  | Interval | Method | Status | Act |
| Python.org  | https://python.org   | 300s     | GET    | Active | E/D |
| ...         | ...                  | ...      | ...    | ...    | ... |
+-----------------------------------------------------------------------+
| Modal / Drawer: Name, URL, Method, Interval, Timeout, Expected Code,  |
|                 Keyword Match, Retry Count, Enabled Toggle            |
+-----------------------------------------------------------------------+
```

### 5.3 Live Monitoring
```text
+-----------------------------------------------------------------------+
| LIVE MONITORING          Filter: [hostname...]   [Grid | Table]       |
+-----------------------------------------------------------------------+
| +------------------+ +------------------+ +------------------+        |
| | python.org  [UP] | | mozilla.org [UP] | | example.io [DOWN]|        |
| | HTTP 200 | 142ms | | HTTP 200 | 210ms | | HTTP 503 | 980ms |        |
| | TLS: 68d | Anom:N| | TLS: 41d | Anom:N| | TLS: 12d | Anom:Y|        |
| | [Sparkline 1h]   | | [Sparkline 1h]   | | Err: Svc Unavail |        |
| +------------------+ +------------------+ +------------------+        |
+-----------------------------------------------------------------------+
```

### 5.4 Performance Analytics
```text
+-----------------------------------------------------------------------+
| PERFORMANCE ANALYTICS     Target: [All / python.org v]  [24h | 7d]    |
+-----------------------------------------------------------------------+
| Latency Percentiles: [P50: 120ms] [P95: 340ms] [P99: 610ms]           |
+-----------------------------------------------------------------------+
| +----------------------------------+ +------------------------------+ |
| | Stacked Latency Breakdown        | | HTTP Archive Comparison      | |
| | [DNS | TCP | TLS | TTFB | Total] | | Local TTFB vs Industry P50   | |
| +----------------------------------+ +------------------------------+ |
| +-------------------------------------------------------------------+ |
| | Hourly / Daily Latency & Failure Heatmap (UTC)                    | |
| +-------------------------------------------------------------------+ |
+-----------------------------------------------------------------------+
```

### 5.5 Network Intelligence
```text
+-----------------------------------------------------------------------+
| NETWORK INTELLIGENCE (RIPE Atlas & Local Correlation)                 |
+-----------------------------------------------------------------------+
| Target: [python.org v]   Local RTT: 142ms   RIPE Global Avg: 48ms     |
+-----------------------------------------------------------------------+
| +----------------------------------+ +------------------------------+ |
| | Regional Latency Map / Table     | | Local vs. Global Divergence  | |
| | US-East | EU-West | AP-South     | | [Dual-line comparison chart] | |
| +----------------------------------+ +------------------------------+ |
| Diagnosis Hint: "Local latency elevated while global probes normal"   |
+-----------------------------------------------------------------------+
```

### 5.6 AI Insights
```text
+-----------------------------------------------------------------------+
| AI INSIGHTS (Anomaly Detection & Forecasting)                         |
+-----------------------------------------------------------------------+
| Model Status: IsolationForest v1.0 | Forecaster v1.0 | RF: Inactive   |
+-----------------------------------------------------------------------+
| +----------------------------------+ +------------------------------+ |
| | Anomaly Score Timeline           | | Latency Forecast (+1h/+6h)   | |
| | [Score plot + threshold line]    | | [Actual vs Predicted + Band] | |
| +----------------------------------+ +------------------------------+ |
| +-------------------------------------------------------------------+ |
| | Flagged Anomalies: Timestamp | Target | Score | Top Contributing  | |
| +-------------------------------------------------------------------+ |
+-----------------------------------------------------------------------+
```

### 5.7 Incident Management
```text
+-----------------------------------------------------------------------+
| INCIDENT MANAGEMENT        Filter: [Open | Acknowledged | Resolved]   |
+-----------------------------------------------------------------------+
| ID  | Target     | Severity | Started (UTC)       | Duration | State  |
| #14 | api.ex.com | Critical | 2026-12-09 06:40:00 | 12m      | Open   |
| #13 | bbc.com    | Warning  | 2026-12-08 18:10:00 | 5m       | Closed |
+-----------------------------------------------------------------------+
| Incident Detail Drawer: Trigger Check, Root-Cause Hint, Alerts Sent,  |
|                         [Acknowledge] [Resolve]                       |
+-----------------------------------------------------------------------+
```

### 5.8 Security Centre
```text
+-----------------------------------------------------------------------+
| SECURITY CENTRE (TLS & Certificate Posture)                           |
+-----------------------------------------------------------------------+
| KPIs: [Valid Certs: 12] [Expiring <30d: 1] [Expiring <7d: 0]          |
+-----------------------------------------------------------------------+
| Target         | TLS Version | Cipher Suite     | Days Left | Status  |
| wikipedia.org  | TLSv1.3     | TLS_AES_256_GCM  | 25 days   | Warning |
| python.org     | TLSv1.3     | TLS_AES_256_GCM  | 68 days   | Healthy |
+-----------------------------------------------------------------------+
```

### 5.9 Reports
```text
+-----------------------------------------------------------------------+
| REPORTS & EXPORTS                                                     |
+-----------------------------------------------------------------------+
| Select Target: [All v]   Date Range: [2026-12-01] to [2026-12-09]     |
+-----------------------------------------------------------------------+
| +-------------------------------+ +---------------------------------+ |
| | SLA & Uptime Summary Report   | | Raw Telemetry & ML Exports      | |
| | [Preview Table]               | | [Download Checks CSV]           | |
| | [Export PDF / Printable HTML] | | [Download Incidents JSON/CSV]   | |
| +-------------------------------+ +---------------------------------+ |
+-----------------------------------------------------------------------+
```

---

## 6. Development Roadmap

```mermaid
flowchart LR
    P1["Phase 1: Core Refactor & DB"] --> P2["Phase 2: Enhanced Prober & Incidents"]
    P2 --> P3["Phase 3: Alerting & Target CRUD"]
    P2 --> P4["Phase 4: External Datasets (RIPE & HAR)"]
    P3 --> P5["Phase 5: Dashboard 2.0 (9 Views)"]
    P4 --> P6["Phase 6: ML Pipelines (IF, Forecast, RF)"]
    P5 --> P6
```

| Phase | Scope & Deliverables | Dependencies |
| :--- | :--- | :--- |
| **Phase 1: Modularization & Normalized DB** | Split `app.py` into package modules; implement SQLite WAL mode, migrations, and `targets` / `checks` / `incidents` / `alerts` / `network_measurements` / `model_predictions` tables; migrate existing `SITES` into `targets`. | Existing WebSentinel 1.0 |
| **Phase 2: Enhanced Monitoring Engine** | Implement decomposed timings (`dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`), TLS cipher/protocol capture, confirmation retries, and incident open/resolve lifecycle tracking. | Phase 1 |
| **Phase 3: Target CRUD & Alerting Engine** | Add `/api/v2/targets` CRUD endpoints, alert rules, deduplication, and webhook/email dispatchers; update `requirements.txt` as needed. | Phase 1, Phase 2 |
| **Phase 4: External Dataset Integration** | Build RIPE Atlas and HTTP Archive ETL adapters, scheduled sync jobs, and baseline storage in `network_measurements`. | Phase 1, Phase 2 |
| **Phase 5: Dashboard 2.0 Frontend** | Build the 9-view UI with incremental DOM updates, time-range filtering, decomposed latency charts, incident drawer, and security posture table. | Phase 3, Phase 4 |
| **Phase 6: ML & Predictive Analytics** | Implement feature engineering, Isolation Forest anomaly detection, time-series latency forecasting, walk-forward validation, and conditional Random Forest training once labeled incident data is accumulated. | Phase 4, Phase 5 (and sufficient historical telemetry) |
