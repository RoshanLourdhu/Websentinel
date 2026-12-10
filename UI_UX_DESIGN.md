# WebSentinel 2.0 — Interactive Dashboard UI/UX Design

> **Status:** UI/UX Specification (Design-Only).  
> **Target Stack:** Modular HTML, CSS, and Vanilla ES Modules with a lightweight charting library (e.g., Chart.js), preserving zero-build-step local deployment.

---

## 1. Visual Design System & Layout

### 1.1 Dark Theme Palette
- **Canvas Background:** `#091524` (deep slate navy)
- **Surface / Card:** `#102337` with `1px solid #294154` border (`border-radius: 8px`)
- **Primary Accent:** `#65e4ed` (cyan — primary actions, active nav, KPI highlights)
- **Semantic Status Colors:**
  - Operational / Healthy: `#53d9ae` (mint green)
  - Warning / Degraded / Expiring `< 30d`: `#f5b971` (amber)
  - Critical / Down / Anomaly: `#ff7d85` (coral red)
  - Pending / Unknown: `#8093a5` (muted slate)
- **Typography:** System UI sans-serif for UI labels; monospace (`ui-monospace`) for URLs, IPs, HTTP codes, timestamps, and latency numbers (`tabular-nums`).

### 1.2 Global Shell & Responsiveness
- **Desktop (`>= 1024px`):** Fixed 240px left sidebar + sticky 60px top utility bar + scrollable fluid main content (`max-width: 1440px`).
- **Tablet (`768px – 1023px`):** Collapsible icon-rail sidebar + 2-column chart grids.
- **Mobile (`< 768px`):** Slide-over hamburger drawer for navigation, stacked 1-column cards/charts, horizontally scrollable data tables.
- **Interactive Controls Across Views:**
  - **Date Range Selector:** `1h | 24h | 7d | 30d | Custom`
  - **Search & Filter Bar:** Instant hostname/status/severity filtering
  - **Tooltips:** Hover tooltips on all charts (exact UTC timestamp, value, phase breakdown) and info `(i)` badges explaining heuristic scores, percentiles, and ML readiness.
  - **Incremental DOM Updates:** Patch KPI text, table rows, and chart datasets in-place rather than replacing `innerHTML` wholesale, preserving scroll position and input focus.

---

## 2. Detailed Page Wireframes (10 Views)

### 2.1 Overview Dashboard
```text
+-----------------------------------------------------------------------------+
| [=] WEBSENTINEL 2.0        [Range: 24h v]   [Run Sweep]   ● Live (4s)       |
+-------------------+---------------------------------------------------------+
| > Overview        | [Targets: 12] [Online: 11] [Down: 1] [Open Inc: 1] [AI:2]|
|   Websites        +---------------------------------------------------------+
|   Live Grid       | +--------------------------+ +------------------------+ |
|   Performance     | | Fleet Uptime & Avg ms    | | Active Incidents       | |
|   Network Intel   | | [Dual-Axis Area Chart]   | | ! api.ex.com (503, 6m) | |
|   AI Insights     | | (Tooltip on hover)       | |   [Acknowledge] [View] | |
|   Incidents       | +--------------------------+ +------------------------+ |
|   Security Centre | +-----------------------------------------------------+ |
|   Reports         | | Reliability Leaderboard  [Search...] [All | Up | Down]| |
|                   | | Host | Status | Uptime% | P50 | P95 | TLS | Score   | |
+-------------------+---------------------------------------------------------+
```

### 2.2 Website Management Page
```text
+-----------------------------------------------------------------------------+
| WEBSITE MANAGEMENT           Search: [_________]  Status: [All v]  [+ Add]  |
+-----------------------------------------------------------------------------+
| Name        | URL                  | Interval | Method | Retry | State | Act |
| Python.org  | https://python.org   | 300s     | GET    | 1     | [ON]  | E D |
| Mozilla.org | https://mozilla.org  | 300s     | GET    | 1     | [ON]  | E D |
| Test API    | https://api.ex.com   | 60s      | HEAD   | 2     | [OFF] | E D |
+-----------------------------------------------------------------------------+
| Pagination: < 1 / 1 >                                  Showing 12 of 12     |
+-----------------------------------------------------------------------------+
```

### 2.3 Add Website Form (Drawer / Modal + Initial Assessment)
```text
+-----------------------------------------------------------------------------+
| ADD NEW WEBSITE                                                        [X]  |
+-----------------------------------------------------------------------------+
| Target URL *:      [https://example.com              ]  [Run Assessment]    |
| Display Name:      [Example Portal                   ]                      |
| HTTP Method:       (o) GET   ( ) HEAD                                       |
| Check Interval:    [300s v]     Timeout: [10s v]     Retries: [1 v]         |
| Expected Status:   [200   ]     TLS Warn Threshold:  [30 days]              |
| Body Keyword:      [Welcome                          ] (optional)           |
+-----------------------------------------------------------------------------+
| INITIAL ASSESSMENT PREVIEW (Live Result)                                    |
| Status: 200 OK | Total: 184 ms (DNS 12 | TCP 28 | TLS 44 | TTFB 92)         |
| IP: 93.184.216.34 | TLSv1.3 (90d left) | Security Headers: 4/6 Present      |
+-----------------------------------------------------------------------------+
|                                                [Cancel]   [Save Target]     |
+-----------------------------------------------------------------------------+
```

### 2.4 Individual Website Details Page
```text
+-----------------------------------------------------------------------------+
| <- Back   PYTHON.ORG (https://www.python.org)   [● UP]   [Check Now] [Edit] |
+-----------------------------------------------------------------------------+
| [Uptime: 99.9%] [P50: 118ms] [P95: 290ms] [P99: 440ms] [TLS: 68d (TLSv1.3)] |
+-----------------------------------------------------------------------------+
| +-----------------------------------+ +-----------------------------------+ |
| | Stacked Latency Phases (24h)      | | DNS & TLS Technical Profile       | |
| | [Area: DNS | TCP | TLS | TTFB]    | | IP: 151.101.1.223 (A / AAAA)      | |
| +-----------------------------------+ | MX/NS: present | Issuer: DigiCert | |
|                                       | Cipher: TLS_AES_256_GCM_SHA384    | |
|                                       +-----------------------------------+ |
| +-----------------------------------+ +-----------------------------------+ |
| | Latest HTTP Response Headers      | | Recent Checks (Last 50)           | |
| | Server, Cache-Control, HSTS, CSP  | | Time | Code | Total ms | Error    | |
+---------------------------------------+-----------------------------------+
```

### 2.5 Performance Analytics Page
```text
+-----------------------------------------------------------------------------+
| PERFORMANCE ANALYTICS   Compare: [python.org x] [mozilla.org x] [+ Add]     |
|                         Range: [7d v]   Granularity: [1h v]                 |
+-----------------------------------------------------------------------------+
| [P50: 124ms]   [P95: 310ms]   [P99: 520ms]   [HTTP Archive Median: 380ms]   |
+-----------------------------------------------------------------------------+
| +-----------------------------------+ +-----------------------------------+ |
| | Multi-Website Latency Comparison  | | Phase Breakdown Comparison        | |
| | [Multi-Line Chart + Tooltip]      | | [Grouped Bar: DNS/TCP/TLS/TTFB]   | |
| +-----------------------------------+ +-----------------------------------+ |
| +-------------------------------------------------------------------------+ |
| | Hourly UTC Latency & Failure Heatmap (7 Days x 24 Hours)                | |
| +-------------------------------------------------------------------------+ |
+-----------------------------------------------------------------------------+
```

### 2.6 Network Intelligence Page
```text
+-----------------------------------------------------------------------------+
| NETWORK INTELLIGENCE   Target: [python.org v]   Range: [24h v]              |
+-----------------------------------------------------------------------------+
| Local RTT: 142ms   |   RIPE Global Avg: 48ms   |   Divergence: 2.96x        |
| Diagnostic Hint: "Local latency elevated; global vantage points nominal."   |
+-----------------------------------------------------------------------------+
| +-----------------------------------+ +-----------------------------------+ |
| | Local vs. Global Latency Trend    | | RIPE Atlas Regional Vantage Table | |
| | [Dual-Line Chart]                 | | Region | ASN | Avg ms | Loss %    | |
| +-----------------------------------+ +-----------------------------------+ |
+-----------------------------------------------------------------------------+
```

### 2.7 AI Insights Page
```text
+-----------------------------------------------------------------------------+
| AI INSIGHTS & ANOMALY DETECTION    Target: [All v]   Model: IsolationForest |
+-----------------------------------------------------------------------------+
| Readiness Banner: "14 days collected (4,032 checks/site) — Model Active"    |
+-----------------------------------------------------------------------------+
| +-----------------------------------+ +-----------------------------------+ |
| | Anomaly Score Timeline            | | Latency Forecast (+1h / +6h)      | |
| | [Line Chart + Threshold Line]     | | [Actual + Predicted + Band]       | |
| +-----------------------------------+ +-----------------------------------+ |
| +-------------------------------------------------------------------------+ |
| | Flagged Anomalies: Time | Target | Score | Primary Driver (e.g. TTFB)   | |
| +-------------------------------------------------------------------------+ |
+-----------------------------------------------------------------------------+
```

### 2.8 Incident Management Page
```text
+-----------------------------------------------------------------------------+
| INCIDENT MANAGEMENT   Tabs: [All] [Open (1)] [Acknowledged (0)] [Resolved]  |
+-----------------------------------------------------------------------------+
| [Open Incidents: 1]   [MTTR: 8m 20s]   [MTBF: 42h 15m]   [30d Incidents: 4] |
+-----------------------------------------------------------------------------+
| ID  | Target     | Severity | Started (UTC)       | Duration | State  | Act |
| #14 | api.ex.com | Critical | 2026-12-10 01:40:00 | 6m       | Open   | Ack |
| #13 | bbc.com    | Warning  | 2026-12-08 18:10:00 | 5m       | Closed | View|
+-----------------------------------------------------------------------------+
| Detail Drawer: Trigger Check #412 | Error: HTTP 503 | Hint: Origin 5xx      |
|                Alerts Sent: UI (sent), Webhook (pending)   [Resolve]        |
+-----------------------------------------------------------------------------+
```

### 2.9 Security Centre
```text
+-----------------------------------------------------------------------------+
| WEBSITE SECURITY CENTRE                         [Re-scan All Security]      |
+-----------------------------------------------------------------------------+
| [Valid Certs: 12]  [Expiring <30d: 1]  [Expiring <7d: 0]  [Avg Sec: 78/100] |
+-----------------------------------------------------------------------------+
| Target        | TLS Ver | Days Left | HSTS | CSP | XFO | XCTO | RefPol | Sc |
| python.org    | TLSv1.3 | 68d [OK]  |  Y   |  N  |  Y  |  Y   |   Y    | 83 |
| wikipedia.org | TLSv1.3 | 25d [WARN]|  Y   |  Y  |  N  |  Y   |   Y    | 83 |
+-----------------------------------------------------------------------------+
```

### 2.10 Reports Page
```text
+-----------------------------------------------------------------------------+
| REPORTS & TELEMETRY EXPORTS                                                 |
+-----------------------------------------------------------------------------+
| Targets: [All Targets v]  From: [2026-12-01]  To: [2026-12-10]  [Generate]  |
+-----------------------------------------------------------------------------+
| +-----------------------------------+ +-----------------------------------+ |
| | SLA Summary Preview               | | Export Actions                    | |
| | Target | Uptime% | P95 | MTTR     | | [Download Checks CSV]             | |
| | ...    | ...     | ... | ...      | | [Download Incidents JSON]         | |
| |                                   | | [Print / Save PDF Report]         | |
| +-----------------------------------+ +-----------------------------------+ |
+-----------------------------------------------------------------------------+
```
