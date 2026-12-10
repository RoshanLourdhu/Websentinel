# WebSentinel 2.0 — Product Requirements & Security Specification

> **Status:** Updated Post-Phase 2 Implementation.  
> **Scope:** Core MVP modules (Overview, Website Management, Initial Assessment, Website Intelligence, Performance Analytics, Network Intelligence, Incident Management, Security Centre, Reports/CSV) and SSRF controls are implemented in `websentinel/` and `static/`. RIPE Atlas, HTTP Archive, AI Anomaly Detection, and AI Website Assistant remain planned for future phases.

---

## 1. Functional Requirements by Module

### 1.1 Interactive Overview Dashboard
- **User Actions:** View global fleet health, switch time windows (`1h`, `24h`, `7d`, `30d`), trigger a manual sweep, filter/sort leaderboard, click any target to open Individual Website Intelligence.
- **Required Inputs:** Time range (`range`), optional tag/status filter (`all | up | down`).
- **Expected Outputs:** KPI summary cards (Total Targets, Online, Failed, Active Incidents, Anomaly Alerts), global uptime trend chart, active incident list, reliability leaderboard.
- **Data Requirements:** `targets`, `checks` (within time window), `incidents` (`status != 'resolved'`), `model_predictions` (latest anomaly flags).
- **Backend Requirements:** `GET /api/v2/overview?range=24h` returning aggregated KPIs, time-bucketed uptime/latency series, open incidents, and target summary rows.
- **Frontend Components:** Top bar (`range` selector, `Run Sweep` button, live sweep indicator), KPI card row, Uptime/Latency Area Chart, Active Incidents panel, Leaderboard table with tooltips.

### 1.2 Website Management
- **User Actions:** Add a new website URL, edit monitoring settings, pause/resume monitoring, delete a target, run an immediate initial assessment.
- **Required Inputs:** `name`, `url`, `method` (`GET`/`HEAD`), `interval_sec`, `timeout_sec`, `expected_status`, `expected_keyword` (optional), `retry_count`, `tls_warn_days`, `enabled`.
- **Expected Outputs:** Validated target record, immediate initial assessment preview (status, latency breakdown, TLS/DNS summary), updated target table.
- **Data Requirements:** `targets` table, initial `checks` + assessment snapshot.
- **Backend Requirements:** `GET /api/v2/targets`, `POST /api/v2/targets`, `POST /api/v2/targets/assess` (dry-run/initial check), `PATCH /api/v2/targets/{id}`, `DELETE /api/v2/targets/{id}` with SSRF & URL validation.
- **Frontend Components:** Searchable/filterable Target Table, Add/Edit Target Drawer/Modal, Initial Assessment Preview card, Pause/Resume toggle, Delete confirmation dialog.

### 1.3 Individual Website Intelligence
- **User Actions:** Inspect a single website's deep technical profile, compare recent checks, inspect DNS/TLS/HTTP headers, review target-specific incidents.
- **Required Inputs:** `target_id`, `range` (`1h | 24h | 7d | 30d`).
- **Expected Outputs:** Target header (URL, status badge, uptime %, P50/P95/P99 latency), decomposed latency chart (`DNS`, `TCP`, `TLS`, `TTFB`, `Transfer`), latest HTTP response headers, DNS records (`A`, `AAAA`, `MX`, `NS`), TLS certificate details (`issuer`, `protocol`, `cipher`, `expiry`), recent checks table.
- **Data Requirements:** `targets`, `checks`, `target_assessments` (or snapshot columns for headers/DNS), `incidents`.
- **Backend Requirements:** `GET /api/v2/targets/{id}?range=24h`, `GET /api/v2/targets/{id}/checks?limit=100`, `POST /api/v2/targets/{id}/check`.
- **Frontend Components:** Target Summary Banner, Stacked Latency Breakdown Chart, DNS & TLS Technical Cards, HTTP Headers Inspector, Recent Checks Data Table.

### 1.4 Performance Analytics
- **User Actions:** Analyze latency distributions (`P50`, `P95`, `P99`), compare 2–5 websites side-by-side, inspect hourly/daily UTC latency heatmaps, compare against HTTP Archive baselines.
- **Required Inputs:** `target_ids[]`, `range`, `granularity` (`5m | 1h | 1d`).
- **Expected Outputs:** Percentile KPI cards, multi-target comparison line chart, stacked timing phase chart, UTC hour-of-day heatmap, HTTP Archive benchmark comparison.
- **Data Requirements:** `checks` (`dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`), `network_measurements` (`source = 'http_archive'`).
- **Backend Requirements:** `GET /api/v2/analytics/performance?target_ids=1,2&range=7d` computing percentiles and phase averages.
- **Frontend Components:** Multi-select Target Comparison Picker, Date Range Selector, Percentile Cards, Multi-series Line Chart, Heatmap Grid.

### 1.5 Network Intelligence
- **User Actions:** Compare local probe latency against global RIPE Atlas vantage points, inspect resolved IP/ASN, identify whether degradation is local-network or target-side.
- **Required Inputs:** `target_id`, `range`.
- **Expected Outputs:** Local RTT vs. RIPE Atlas regional RTT comparison chart, regional probe table (`country_code`, `asn`, `rtt_avg_ms`, `packet_loss_pct`), automated diagnostic hint (e.g., *"Local latency elevated while global probes remain nominal"*).
- **Data Requirements:** `checks` (`dns_ms`, `tcp_ms`, `resolved_ip`), `network_measurements` (`source = 'ripe_atlas'`).
- **Backend Requirements:** `GET /api/v2/network/{target_id}?range=24h`, scheduled/on-demand RIPE Atlas ingestion adapter.
- **Frontend Components:** Local vs. Global Divergence Chart, Regional Vantage Table, Diagnostic Callout Banner.

### 1.6 AI Anomaly Detection (AI Insights)
- **User Actions:** Review ML-flagged latency/availability anomalies, inspect anomaly score timelines, view short-horizon latency forecasts, filter flagged events.
- **Required Inputs:** `target_id` (optional), `range`, `min_score` (optional).
- **Expected Outputs:** Model status badge (`IsolationForest` / `Forecaster`), anomaly score timeline with threshold line, actual vs. forecasted latency chart, flagged anomalies table with top contributing timing phase.
- **Data Requirements:** `model_predictions`, `checks`, engineered rolling features (requires minimum 7–14 days of historical checks).
- **Backend Requirements:** `GET /api/v2/ai/insights?target_id=&range=7d`, scheduled feature engineering + Isolation Forest inference job.
- **Frontend Components:** Model Readiness Banner (shows data sufficiency progress if `< 7 days`), Anomaly Score Chart, Forecast Chart, Flagged Anomalies Table.

### 1.7 Incident Management
- **User Actions:** View open/acknowledged/resolved incidents, acknowledge an incident, manually resolve or add notes, inspect trigger check and root-cause hint, view MTTR/MTBF stats.
- **Required Inputs:** `status` (`open | acknowledged | resolved | all`), `target_id`, `incident_id`.
- **Expected Outputs:** Incident list with severity, start time, duration, status; incident detail drawer with trigger check, error message, and alert delivery history; MTTR/MTBF summary cards.
- **Data Requirements:** `incidents`, `checks` (`trigger_check_id`), `alerts`.
- **Backend Requirements:** `GET /api/v2/incidents`, `POST /api/v2/incidents/{id}/acknowledge`, `POST /api/v2/incidents/{id}/resolve`.
- **Frontend Components:** Status Filter Tabs, MTTR/MTBF KPI strip, Incident Table, Incident Detail Drawer.

### 1.8 Website Security Centre
- **User Actions:** Audit TLS posture and HTTP security headers across all monitored websites, filter expiring certificates (`< 30d`, `< 7d`), trigger a security re-scan.
- **Required Inputs:** `filter` (`all | expiring | weak_headers`).
- **Expected Outputs:** TLS posture KPIs (Valid, Expiring `< 30d`, Expiring `< 7d`), certificate inventory table (`tls_protocol`, `tls_cipher`, `tls_issuer`, `tls_days_remaining`), security header compliance matrix (`HSTS`, `CSP`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`).
- **Data Requirements:** `checks` (latest TLS fields), `target_assessments` (security headers & issuer).
- **Backend Requirements:** `GET /api/v2/security/overview`, `POST /api/v2/security/scan/{target_id}`.
- **Frontend Components:** Certificate Expiry KPI Cards, TLS & Cipher Table, Security Header Compliance Matrix with pass/warn tooltips.

### 1.9 Reports and Exports
- **User Actions:** Generate SLA/uptime summary reports for a custom date range and target selection, download raw telemetry CSV, export incidents JSON/CSV, print/save formatted HTML report.
- **Required Inputs:** `target_ids[]`, `start_date`, `end_date`, `format` (`csv | json | html`).
- **Expected Outputs:** Previewable SLA summary table (Uptime %, Total Checks, Incidents, MTTR, P95 Latency) and downloadable CSV/JSON/printable report.
- **Data Requirements:** `targets`, `checks`, `incidents`.
- **Backend Requirements:** `GET /api/v2/reports/summary`, `GET /api/v2/reports/export?format=csv` (with CSV formula-injection neutralization), plus backward-compatible `GET /report.csv`.
- **Frontend Components:** Report Builder Controls (Target picker, Date range), SLA Summary Preview Table, Export Action Buttons.

### 1.10 AI Website Assistant (Future Phase)
- **User Actions:** Ask natural-language questions about monitored websites, recent incidents, or latency spikes (e.g., *"Why did example.com slow down yesterday?"*).
- **Required Inputs:** Natural-language prompt + optional `target_id` / `range` context.
- **Expected Outputs:** Grounded summary citing actual SQLite telemetry (`checks`, `incidents`, `model_predictions`, `network_measurements`).
- **Data Requirements:** Read-only query tool layer over SQLite + optional local LLM (e.g., Ollama) or structured template engine.
- **Backend Requirements:** `POST /api/v2/assistant/query` (strictly read-only SQL/metric context injection; deferred to post-MVP).
- **Frontend Components:** Slide-over Assistant Drawer with suggested prompts and citation links to incidents/targets.

---

## 2. Website Intelligence & Initial Assessment Boundaries

When a user adds a website URL, WebSentinel can safely run an **Initial Website Assessment**. Below is the exact technical classification of what can and cannot be collected from an external URL:

| Category | Metrics & Attributes | Collection Mechanism |
| :--- | :--- | :--- |
| **A. Basic HTTP/HTTPS Probe** | `HTTP status code`, `Response time (total_ms)`, `Redirect count`, `Response size (bytes)`, `HTTP response headers`, `Security headers` (`Strict-Transport-Security`, `Content-Security-Policy`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`), and derived `Average`, `Median (P50)`, `P95`, `P99` latency over history | Standard HTTP/HTTPS client (`urllib` / `httpx` / `http.client`) with redirect tracking and capped body read |
| **B. Additional Network & TLS Logic** | `DNS resolution time (dns_ms)`, `Resolved IP address`, `TCP connection time (tcp_ms)`, `TLS handshake time (tls_ms)`, `TTFB (ttfb_ms)`, `SSL certificate validity`, `SSL issuer`, `SSL expiry date / tls_days`, `TLS protocol` (e.g., `TLSv1.3`), `TLS cipher`, `DNS A / AAAA` records (`socket.getaddrinfo`), and `DNS MX / NS` records (requires a DNS library such as `dnspython` or raw UDP/DoH query) | Explicit socket timing instrumentation (`getaddrinfo` $\rightarrow$ `socket.connect` $\rightarrow$ `ssl.wrap_socket` $\rightarrow$ first byte) + DNS record lookup |
| **C. Browser Automation (Out of Core Scope)** | Client-side Core Web Vitals (`LCP`, `CLS`, `FID`/`INP`), `DOMContentLoaded`, JavaScript console errors, waterfall of third-party subresources | Requires headless browser automation (e.g., Playwright / Chromium); excluded from 5-minute lightweight prober |
| **D. Owner Infrastructure Access Required (Impossible from URL Alone)** | Server CPU/RAM/disk utilization, backend database query latency, application error stack traces, internal microservice traces, origin server logs, CDN cache-hit internals (unless exposed in public headers) | **Cannot be obtained from an external URL alone.** Requires an agent, APM, or authenticated metrics endpoint on the website owner's infrastructure |

---

## 5. Data Collection and Security (Safe Onboarding & Monitoring)

Allowing users to submit arbitrary URLs introduces **Server-Side Request Forgery (SSRF)** and resource-exhaustion risks. All target onboarding and probing must enforce:

1. **URL Validation:**
   - Permit only `http` and `https` schemes (`urlparse(url).scheme in {"http", "https"}`).
   - Reject embedded credentials (`username`/`password` in URL), non-standard control characters, and empty hostnames.
   - Normalize and store canonical URLs.
2. **SSRF & Private Network Protection:**
   - Resolve hostname DNS **before** connecting and validate **every** returned IP address (`A` and `AAAA`) using Python's `ipaddress` module.
   - Block `is_private`, `is_loopback` (`127.0.0.0/8`, `::1`), `is_link_local` (`169.254.0.0/16` cloud metadata IPs), `is_multicast`, `is_reserved`, and `is_unspecified` (`0.0.0.0`) unless an explicit admin configuration flag (`ALLOW_PRIVATE_TARGETS=true`) is enabled for internal lab testing.
   - Mitigate DNS rebinding by connecting directly to the validated IP while setting the `Host` header and SNI `server_hostname`.
3. **Redirect Destination Validation:**
   - Disable blind automatic redirect following (`allow_redirects=False` / custom `HTTPRedirectHandler`).
   - On each `3xx` hop (max `5` redirects), re-run full URL + DNS + private-IP validation on the `Location` target before following.
4. **Rate Limits, Timeouts & Response Size Caps:**
   - **Minimum interval:** Enforce `interval_sec >= 60` per target; rate-limit manual `POST /check` and `POST /api/v2/targets/assess` requests (e.g., cooldown of 10–15 seconds per target).
   - **Concurrency cap:** Bound worker pool (`max_workers <= 10`) and total active targets.
   - **Strict timeouts:** DNS/TCP `<= 5s`, TLS `<= 5s`, total HTTP request `<= 15s` (configurable up to 30s max).
   - **Max response size:** Stream response body up to a hard cap (e.g., `1 MB` or `2 MB` max, or `64 KB` when only checking keyword/headers) to prevent memory exhaustion on large files.
5. **Website Ownership & Authorization Considerations:**
   - WebSentinel is a single-user/local observability tool, not an aggressive scanner. Send an honest `User-Agent` (`WebSentinel/2.0`), honor reasonable intervals (`>= 60s`), avoid intrusive scanning paths, and optionally support a domain verification note/disclaimer reminding users to monitor only websites they own or are authorized to test.

---

## 6. Database and API Impact

### 6.1 Review of the 6-Table Schema (`PHASE1_IMPLEMENTATION_PLAN.md`)
The 6-table schema (`targets`, `checks`, `incidents`, `alerts`, `network_measurements`, `model_predictions`) covers core monitoring, incidents, alerts, external benchmarks, and ML predictions. To support **Individual Website Intelligence** and **Website Security Centre** without bloating every 5-minute `checks` row with large JSON header/DNS blobs, we need:

1. **Additional columns on `checks`:**
   - `resolved_ip TEXT` (the IP actually connected to during the check)
   - `tls_issuer TEXT` (certificate issuer CN/O)
2. **One new table (`target_assessments`):**
   - Stores periodic or on-demand deep inspection snapshots (`target_id FK`, `assessed_at`, `dns_a_json`, `dns_aaaa_json`, `dns_mx_json`, `dns_ns_json`, `security_headers_json`, `http_headers_json`, `security_score`, `tls_issuer`, `tls_subject`, `tls_expires_at`).
   - Keeps `checks` lean and fast for time-series queries while giving **Website Intelligence** and **Security Centre** rich structured data.

### 6.2 Proposed REST API Endpoints (`/api/v2/*`)

| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/`, `/api`, `/check`, `/report.csv` | `GET`, `POST` | Backward-compatible v1 endpoints |
| `/healthz` | `GET` | Service, DB, and scheduler health |
| `/api/v2/overview` | `GET` | Dashboard KPIs, uptime series, open incidents, leaderboard |
| `/api/v2/targets` | `GET`, `POST` | List targets / create new target (with SSRF validation) |
| `/api/v2/targets/assess` | `POST` | Run immediate initial assessment on a candidate URL |
| `/api/v2/targets/{id}` | `GET`, `PATCH`, `DELETE` | Target details, update config, delete target |
| `/api/v2/targets/{id}/check` | `POST` | Trigger immediate check for one target |
| `/api/v2/targets/{id}/checks` | `GET` | Paginated check history for target |
| `/api/v2/analytics/performance` | `GET` | Percentiles (`P50`/`P95`/`P99`), timing phases, comparison, heatmap |
| `/api/v2/network/{target_id}` | `GET` | Local vs. RIPE Atlas comparison & diagnostic hint |
| `/api/v2/ai/insights` | `GET` | Anomaly scores, forecasts, flagged events, model readiness |
| `/api/v2/incidents` | `GET` | List incidents with status filters & MTTR/MTBF |
| `/api/v2/incidents/{id}/acknowledge` | `POST` | Acknowledge an open incident |
| `/api/v2/incidents/{id}/resolve` | `POST` | Resolve an incident |
| `/api/v2/security/overview` | `GET` | TLS expiry & security header compliance across targets |
| `/api/v2/security/scan/{target_id}` | `POST` | Refresh deep security/DNS assessment |
| `/api/v2/reports/summary` | `GET` | SLA & uptime summary for date range |
| `/api/v2/reports/export` | `GET` | Export CSV/JSON/HTML report |
| `/api/v2/assistant/query` | `POST` | Future AI assistant query endpoint (Phase 6+) |
