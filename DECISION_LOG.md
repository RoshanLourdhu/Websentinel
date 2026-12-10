# WebSentinel 2.0 — Architecture & Design Decision Log

> **Status:** Updated Post-Phase 2 Implementation (Phases 1 & 2 Complete).  
> **Implemented Stack:** Modular `websentinel/` package on **FastAPI + Uvicorn**, **SQLite (WAL mode, `user_version = 2`)** with 7 tables (`targets`, `checks`, `target_assessments`, `incidents`, `alerts`, `network_measurements`, `model_predictions`), and **HTML / CSS / Vanilla ES Modules** with zero-dependency SVG charting (`static/js/charts.js`). ML (`pandas`/`scikit-learn`), external datasets, and Ollama remain deferred to future phases.

---

## Existing Capabilities vs. Proposed Capabilities

| Layer | Existing (WebSentinel 1.0) | Approved Target (WebSentinel 2.0) |
| :--- | :--- | :--- |
| **Runtime & Server** | Single-file `app.py` using `ThreadingHTTPServer` | Modular Python package using **FastAPI + Uvicorn** |
| **Frontend** | Single-file `index.html` (4 lines, full DOM redraw) | Modular **HTML / CSS / Vanilla ES Modules** + lightweight charting (no Node/React build step) |
| **Database** | Single `checks` table in `sentinel.db` | Normalized **SQLite (WAL mode)** with 6 tables (`targets`, `checks`, `incidents`, `alerts`, `network_measurements`, `model_predictions`) |
| **Monitoring** | Total HTTP `ms` + port-443 `tls_days` | Decomposed timings (`dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`), confirmation retries, TLS protocol/cipher |
| **Datasets** | Local `checks` only | Primary self-collected dataset + optional **RIPE Atlas** & **HTTP Archive** baselines |
| **Analytics & ML** | Heuristic leaderboard score | **Isolation Forest** (first ML model), rolling statistical baselines, later Time-Series Forecasting & conditional Random Forest |

---

## 1. Final Primary Dataset Selection

- **Selected Primary Dataset:** **Self-Collected Website Reliability and Performance Dataset** generated continuously by WebSentinel's upgraded monitoring engine.
- **Rationale:**
  - Existing `probe(site)` in `app.py` already collects basic availability (`ok`, `code`, `ms`, `tls_days`), proving the local collection loop works.
  - External datasets (**RIPE Atlas** and **HTTP Archive**) serve as **contextual/benchmark enrichment** in `network_measurements`, not as replacements for target-specific telemetry.
- **Collection & Volume Target:**
  - Continuous 5-minute sweeps (`288` samples/day/target) across configured targets.
  - Minimum **7–14 days** (`~2,000–4,000` samples per target) before running initial Isolation Forest experiments.
- **Missing Value & Failed Check Policy:**
  - Failed checks (`is_up = 0`) must store `NULL` (not `0`) for unreached timing phases (`dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`).
  - ML pipelines must preserve `is_up` and missingness indicator flags, imputing missing numeric timings with target-specific medians rather than `0`.

---

## 2. Final Dataset Attributes

| Attribute | Type | Source | Status |
| :--- | :--- | :--- | :--- |
| `target_id`, `checked_at` | `int`, `UTC ISO-8601` | Scheduler | Existing (`site`, `ts`) → Normalized |
| `status_code`, `is_up` | `int`, `0/1` | HTTP Prober | Existing (`code`, `ok`) |
| `error_type`, `error_message` | `str`, `str` | Prober Exception Classifier | Existing (`error`) → Categorized |
| `dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms` | `float` (nullable) | Decomposed Probe Timers | **New** (replaces single `ms`) |
| `redirect_count`, `response_bytes` | `int`, `int` | HTTP Prober | **New** |
| `tls_days_remaining`, `tls_protocol`, `tls_cipher` | `int`, `str`, `str` | TLS Inspector | Existing (`tls_days`) + **New** |
| `is_retry`, `sweep_id` | `0/1`, `str` | Sweep Coordinator | **New** |

**Explicitly Excluded from Primary Dataset:** Full headless-browser rendering metrics (LCP/CLS) and per-sweep traceroute hop lists (too heavy/noisy for 5-minute sweeps).

---

## 3. Final Database Schema (SQLite + WAL Mode)

All 6 proposed tables from `DESIGN.md` are approved, with refined columns and indexes:

1. **`targets`**: `id` (PK), `name`, `url` (UNIQUE), `method`, `interval_sec`, `timeout_sec`, `expected_status`, `expected_keyword`, `retry_count`, `tls_warn_days` *(added)*, `enabled`, `created_at`, `updated_at`.
2. **`checks`**: `id` (PK), `target_id` (FK → `targets.id`), `sweep_id` *(added)*, `is_retry` *(added)*, `checked_at`, `status_code`, `is_up`, `dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`, `redirect_count`, `response_bytes`, `tls_days_remaining`, `tls_protocol`, `tls_cipher`, `error_type`, `error_message`.
   - Indexes: `(target_id, checked_at)`, `(checked_at)`.
3. **`incidents`**: `id` (PK), `target_id` (FK → `targets.id`), `status` (`open|acknowledged|resolved`), `severity`, `started_at`, `resolved_at`, `duration_sec`, `trigger_check_id` (FK → `checks.id`), `summary`, `root_cause_hint`.
   - Indexes: `(status, started_at)`, `(target_id, status)`.
4. **`alerts`**: `id` (PK), `target_id` (FK → `targets.id`, NOT NULL), `incident_id` (FK → `incidents.id`, NULLABLE), `alert_type`, `severity`, `channel`, `message`, `delivery_status`, `created_at`, `acknowledged_at`.
   - Index: `(delivery_status, created_at)`.
5. **`network_measurements`**: `id` (PK), `target_id` (FK → `targets.id`), `source` (`ripe_atlas|http_archive`), `vantage_point`, `country_code`, `asn`, `rtt_min_ms`, `rtt_avg_ms`, `rtt_max_ms`, `packet_loss_pct`, `baseline_ttfb_ms`, `measured_at`.
6. **`model_predictions`**: `id` (PK), `target_id` (FK → `targets.id`), `check_id` (FK → `checks.id`), `model_name`, `model_version`, `prediction_type`, `anomaly_score`, `is_anomaly`, `predicted_ms`, `failure_probability`, `forecast_horizon`, `predicted_at`.
   - Index: `(target_id, model_name, predicted_at)`.

**Retention Policy:** Retain raw `checks` and `model_predictions` for 30–90 days (with scheduled pruning); retain `incidents` and `alerts` indefinitely.

---

## 4. Selected First ML Algorithm

- **Selected First Model:** **Isolation Forest** (unsupervised anomaly detection) alongside simple rolling `z`-score baselines.
- **Why First:**
  - Requires **no labeled incident data** (unlike Random Forest).
  - Handles multivariate decomposed timings (`dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`) and cyclical time features (`hour_sin`, `hour_cos`).
  - Scales better to streaming per-check inference than Local Outlier Factor (`LOF`).
- **Deferred Models:**
  - **Time-Series Forecasting (ARIMA / Lag Regression):** Phase 6B after 14+ days of regular checks.
  - **Random Forest Classifier:** Phase 6C, strictly gated on accumulating sufficient labeled incident windows.
  - **Local Outlier Factor (LOF):** Optional offline benchmark only.

---

## 5. Final Proposed Technology Stack

| Component | Decision | Rationale |
| :--- | :--- | :--- |
| **Backend Framework** | **FastAPI + Uvicorn** | Clean REST routing, Pydantic validation for target CRUD, async readiness, auto-generated OpenAPI docs. |
| **Database** | **SQLite (WAL mode)** | Zero-ops, single-file portability, sufficient for single-node monitoring (10–100 targets). |
| **Frontend** | **HTML / CSS / Vanilla ES Modules** (+ lightweight charting lib) | Avoids Node/React build complexity while supporting 9 modular views and incremental DOM updates. |
| **ML & Data** | **Pandas + Scikit-learn + Joblib** | Standard, well-tested Python stack for feature engineering and Isolation Forest. |
| **Local LLM (Ollama)** | **Deferred (Post-MVP)** | Heavy resource overhead and unnecessary before deterministic diagnostics and ML anomaly scoring are proven. |

---

## 6. Architecture Decisions

1. **Modular Package Layout:** Decompose `app.py` into `config`, `storage`, `prober`, `incidents`, `alerts`, `ingestion`, `ml`, and `api` modules.
2. **Explicit Connection Management:** Replace unclosed `with db() as c:` calls with explicit connection closing and `PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`.
3. **Confirmation Retries:** Perform `retry_count` confirmation checks before opening an `incidents` record to eliminate transient single-packet false positives.
4. **Backward Compatibility:** Preserve `/` dashboard entry and `/report.csv` export path during the 2.0 transition.

---

## 7. Implementation Sequence

1. **Phase 1 — Core Refactor & Normalized DB:** Modularize Python package, implement SQLite WAL schema & migrations, migrate `SITES` into `targets`, set up FastAPI app.
2. **Phase 2 — Enhanced Monitoring & Incident Engine:** Implement decomposed timings (`dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`), TLS cipher/protocol capture, retry confirmation, and `incidents` open/resolve lifecycle.
3. **Phase 3 — Target CRUD & Alerting:** Build `/api/v2/targets` CRUD, alert rules, deduplication, and webhook/email dispatchers.
4. **Phase 4 — External Dataset Integration:** Add RIPE Atlas and HTTP Archive adapters writing to `network_measurements`.
5. **Phase 5 — Dashboard 2.0 Frontend:** Build the 9-view ES-module SPA with incremental DOM updates and charts.
6. **Phase 6 — ML & Predictive Analytics:** Implement feature engineering, Isolation Forest anomaly detection, walk-forward validation, and later forecasting / conditional Random Forest.

---

## 8. Technical Risks & Mitigation

| Risk | Impact | Mitigation |
| :--- | :--- | :--- |
| **Insufficient historical data for ML** | Unstable baselines or high false-positive rate | Enforce minimum 7–14 day collection gate before enabling Isolation Forest alerts; start with rolling `z`-score thresholds. |
| **SQLite write contention under concurrent jobs** | `database is locked` errors | Enable `WAL` mode, set `busy_timeout`, keep write transactions short, and serialize writes via a DB writer queue/lock if needed. |
| **Local network outages misclassified as target outages** | False incident storms across all targets | Correlate simultaneous multi-target failures and compare against RIPE Atlas global measurements before raising critical alerts. |
| **SSRF via dynamic user-added URLs** | Security risk if exposed beyond localhost | Validate URL schemes (`http`/`https` only), block private/loopback/link-local IP ranges by default, and bind to `127.0.0.1` unless explicitly configured. |
| **Unbounded database growth** | Degraded query latency over months | Add composite time indexes and scheduled retention pruning (30–90 days for raw `checks`). |
