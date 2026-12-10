# WebSentinel 2.0 API Reference

Base URL: `http://127.0.0.1:8767`

## Health & Backward-Compatible Endpoints
- `GET /` — Serves `index.html` SPA
- `GET /healthz` — Service & database health check
- `GET /api` — Legacy summary JSON
- `POST /check` — Legacy immediate check trigger
- `GET /report.csv` — Legacy CSV export

## Website Targets & Assessments
- `GET /api/v2/targets` — List all registered targets with latest check status
- `POST /api/v2/targets/verify` — Validate URL syntax, SSRF rules, DNS, and reachability without saving
- `POST /api/v2/targets` — Register a new normalized target (deduplicates existing normalized URLs)
- `GET /api/v2/targets/{target_id}` — Get target details
- `PATCH /api/v2/targets/{target_id}` — Update target (`enabled`, `interval_sec`, `threshold_ms`, `name`, etc.)
- `DELETE /api/v2/targets/{target_id}` — Remove target
- `POST /api/v2/targets/{target_id}/check` — Run immediate live probe
- `POST /api/v2/targets/{target_id}/assess` — Run initial website assessment
- `GET /api/v2/targets/{target_id}/assessment` — Fetch latest assessment

## Dashboard, Performance, Network & Security
- `GET /api/v2/dashboard` — Overview KPIs, SSL warnings, active incidents, recent checks
- `GET /api/v2/dashboard/incidents` — Incident summary metrics (MTTR, MTBF, active count)
- `GET /api/v2/targets/{target_id}/performance` — P50/P95/P99 latency, uptime, time-series
- `GET /api/v2/targets/{target_id}/network` — DNS/TCP/TLS/TTFB timing & resolved IPs
- `GET /api/v2/targets/{target_id}/security` — SSL cert validity/expiry & HTTP security headers
- `GET /api/v2/targets/{target_id}/details` — Combined intelligence payload
- `GET /api/v2/reports/summary` / `GET /api/v2/reports/export.csv` — Summary & safe CSV export

## Incidents, Alerts & Notifications
- `GET /api/v2/incidents`, `GET /api/v2/incidents/{incident_id}`, `PATCH /api/v2/incidents/{incident_id}`
- `GET /api/v2/alerts`, `GET /api/v2/alerts/{alert_id}`, `PATCH /api/v2/alerts/{alert_id}`
- `GET /api/v2/alert-rules`, `PATCH /api/v2/alert-rules/{rule_id}`
- `GET /api/v2/notifications`, `POST /api/v2/notifications`, `POST /api/v2/notifications/test`

## Dataset, External Intelligence & Machine Learning
- `GET /api/v2/dataset/records`, `GET /api/v2/dataset/readiness`, `POST /api/v2/dataset/prune`
- `GET /api/v2/external/sources`, `PATCH /api/v2/external/sources/{source_name}`
- `POST /api/v2/external/tranco/sync`, `GET /api/v2/external/tranco`
- `GET /api/v2/external/{target_id}`, `POST /api/v2/external/{target_id}/crux`, `/ripe-atlas`, `/http-archive`
- `GET /api/v2/ml/status`, `POST /api/v2/ml/isolation-forest/train`, `POST /api/v2/ml/isolation-forest/predict`, `GET /api/v2/ml/predictions`, `GET /api/v2/ml/forecast/{target_id}`
- `GET /api/v2/ml/benchmark`, `POST /api/v2/ml/benchmark/train`

## AI Assistant & Settings
- `GET /api/v2/assistant/status`, `POST /api/v2/assistant/test`, `POST /api/v2/assistant/query`
- `GET /api/v2/settings`, `PATCH /api/v2/settings`
