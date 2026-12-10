# WebSentinel 2.0 — Dataset & External Data Documentation

## 1. Primary Dataset (Self-Collected)
WebSentinel's primary dataset is stored in `sentinel.db` (`checks` joined with `targets` and `incidents`) and exposed via `GET /api/v2/dataset/records`.
- **Missing Value Policy:** Unavailable timings (`dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`) are stored as `NULL`, never `0`.
- **Failed Checks:** Separated via `is_up = 0` and excluded from latency averages/percentiles.

## 2. Dataset Quality & Readiness (`GET /api/v2/dataset/readiness`)
Reports total records, per-target counts, collection span (days), missing-value percentages, failure rate, duplicate `(target_id, checked_at)` groups, summary statistics, and explicit ML readiness gates:
- **Isolation Forest:** Requires `>= 7.0` days and `>= 200` samples on at least one target.
- **Latency Forecasting:** Requires `>= 14.0` days and `>= 300` successful samples on at least one target.
- **Random Forest (Future):** Requires `>= 14.0` days and `>= 20` labeled incidents.

## 3. Optional External Integrations (`websentinel/external.py`)
- **RIPE Atlas (`POST /api/v2/external/{id}/ripe-atlas`):** Fetches public vantage-point RTT measurements when reachable and stores them in `network_measurements` (`source = 'ripe_atlas'`), distinctly labeled as external observations.
- **HTTP Archive (`POST /api/v2/external/{id}/http-archive`):** Optional historical benchmark adapter (not live uptime monitoring); fails gracefully when unconfigured.
