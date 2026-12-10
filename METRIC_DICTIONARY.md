# WebSentinel 2.0 — Metric Dictionary

> **Purpose:** Formal definitions, formulas, database mappings, collection methods, and interpretation limits for all WebSentinel 2.0 metrics.  
> **Implementation Status:** Availability (`uptime_pct`, `MTTR`, `MTBF`), Latency (`dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`, `avg_ms`, `P50`, `P95`, `P99`), HTTP/Security (`status_code`, `redirect_count`, `response_bytes`, `tls_days_remaining`, `security_score`), and Reliability Score are implemented in `websentinel/prober.py`, `websentinel/assessor.py`, `websentinel/incidents.py`, and `websentinel/analytics.py`. Predictive ML metrics (`anomaly_score`, `failure_probability`, `predicted_ms`) remain future-phase specifications.

---

## 1. Availability & Reliability Metrics

### 1.1 Uptime Percentage (`uptime_pct`)
- **Definition:** Percentage of completed checks within a selected time window that succeeded (`is_up = 1`).
- **Formula:**
  $$\text{Uptime \%} = \frac{\sum \text{is\_up}}{N_{\text{checks}}} \times 100$$
- **Required DB Fields:** `checks.is_up`, `checks.checked_at`, `checks.target_id`.
- **Collection Method:** Computed via SQL aggregation over `checks` (`AVG(is_up) * 100`).
- **Interpretation:** Measures observed reachability from the WebSentinel host; `100%` means all executed checks passed.
- **Limitations:** Reflects only the intervals when WebSentinel was running and only from its local network vantage point; missed periods when the monitor was offline are not measured.

### 1.2 Mean Time To Recovery (`MTTR`)
- **Definition:** Average duration of resolved incidents for a target or fleet within a time window.
- **Formula:**
  $$\text{MTTR} = \frac{1}{N_{\text{resolved}}} \sum_{i=1}^{N_{\text{resolved}}} (\text{resolved\_at}_i - \text{started\_at}_i)$$
- **Required DB Fields:** `incidents.started_at`, `incidents.resolved_at`, `incidents.duration_sec`, `incidents.status`.
- **Collection Method:** Computed from `incidents` rows where `status = 'resolved'`.
- **Interpretation:** Lower MTTR indicates faster recovery from outages.
- **Limitations:** Resolution precision is bounded by the target's `interval_sec` (e.g., a 5-minute check interval has up to 5-minute granularity).

### 1.3 Mean Time Between Failures (`MTBF`)
- **Definition:** Average elapsed operational time between consecutive incident starts.
- **Formula:**
  $$\text{MTBF} = \frac{\text{Total Observed Window Seconds} - \sum \text{duration\_sec}}{N_{\text{incidents}}}$$
- **Required DB Fields:** `incidents.started_at`, `incidents.duration_sec`, `checks.checked_at`.
- **Collection Method:** Derived from incident counts and total monitored window duration.
- **Interpretation:** Higher MTBF indicates longer uninterrupted stability.
- **Limitations:** Undefined when `N_incidents == 0` (displayed as `N/A` or `> window`); requires continuous monitoring to be accurate.

### 1.4 Reliability Score (`reliability_score`)
- **Definition:** Illustrative `0–100` composite ranking combining observed uptime (80% weight) and average latency (20% weight).
- **Formula:**
  $$\text{Score} = \text{round}\left(0.8 \times \text{Uptime\%} + 20 \times \max\left(0, 1 - \frac{\text{Avg ms}}{2000}\right)\right)$$
- **Required DB Fields:** `checks.is_up`, `checks.total_ms`.
- **Collection Method:** Computed over selected window (`AVG(total_ms)` for `is_up = 1`).
- **Interpretation:** Quick comparative leaderboard metric; `100` requires `100%` uptime and near-zero latency.
- **Limitations:** Heuristic score, not an industry SLA standard; a target with `> 2000 ms` average latency receives `0` on the latency component.

---

## 2. Latency & Network Timing Metrics

### 2.1 Decomposed Timing Phases (`dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`)
- **Definitions:**
  - `dns_ms`: Time to resolve hostname to IP via `socket.getaddrinfo()`.
  - `tcp_ms`: Time for TCP 3-way handshake via `socket.create_connection()`.
  - `tls_ms`: Time for TLS handshake via `ssl_context.wrap_socket()`.
  - `ttfb_ms`: Time from sending HTTP request to receiving the first response byte/status line.
  - `total_ms`: End-to-end probe duration (including redirects if followed).
- **Formula:** Measured via `time.monotonic()` deltas in milliseconds (`round((t_end - t_start) * 1000, 1)`).
- **Required DB Fields:** `checks.dns_ms`, `checks.tcp_ms`, `checks.tls_ms`, `checks.ttfb_ms`, `checks.total_ms`.
- **Collection Method:** Instrumented socket/HTTP prober (`websentinel/prober.py`).
- **Interpretation:** Pinpoints *where* slowness occurs (DNS vs. network RTT vs. TLS vs. origin server processing).
- **Limitations:** Stored as `NULL` when a check fails before reaching a given phase; `dns_ms` may be near-zero when OS DNS cache is warm.

### 2.2 Average Latency (`avg_ms`) & Latency Percentiles (`P50`, `P95`, `P99`)
- **Definitions:**
  - `avg_ms`: Arithmetic mean of `total_ms` for successful checks (`is_up = 1`).
  - `P50` (Median), `P95`, `P99`: 50th, 95th, and 99th percentile values of `total_ms` for successful checks.
- **Formula:** Sorted array index $k = \lceil p \times N \rceil - 1$ (or linear interpolation) over `total_ms WHERE is_up = 1`.
- **Required DB Fields:** `checks.total_ms`, `checks.is_up`, `checks.checked_at`.
- **Collection Method:** Computed in Python/SQL over the selected time window.
- **Interpretation:** `P95` and `P99` expose tail latency spikes hidden by averages.
- **Limitations:** Percentiles on small sample counts ($N < 20$) are noisy; failed/timed-out checks are excluded so timeouts do not distort latency percentiles.

---

## 3. HTTP & Security Metrics

### 3.1 HTTP Status Code, Redirect Count, Response Size
- **Fields:** `checks.status_code`, `checks.redirect_count`, `checks.response_bytes`.
- **Collection Method:** Captured per HTTP probe (capped body read).
- **Limitations:** `response_bytes` reflects the initial HTML/payload size, not total page weight with browser subresources.

### 3.2 TLS Days Remaining (`tls_days_remaining`) & Protocol/Cipher
- **Definition:** Whole days until the leaf certificate's `notAfter` timestamp (`(notAfter - now) / 86400`).
- **Required DB Fields:** `checks.tls_days_remaining`, `checks.tls_protocol`, `checks.tls_cipher`, `target_assessments.tls_issuer`.
- **Interpretation:** `< 30` days triggers a warning; `<= 0` indicates an expired certificate.
- **Limitations:** `NULL` for plain HTTP targets or failed TLS handshakes.

### 3.3 Security Header Score (`security_score`)
- **Definition:** Percentage of recommended HTTP security headers present (`Strict-Transport-Security`, `Content-Security-Policy`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`).
- **Formula:**
  $$\text{Security Score} = \text{round}\left(\frac{\text{Headers Present}}{6} \times 100\right)$$
- **Required DB Fields:** `target_assessments.security_headers_json`, `target_assessments.security_score`.
- **Limitations:** Checks header *presence*, not full policy strictness (e.g., weak `CSP` directives still count as present).

---

## 4. Predictive & ML Metrics

### 4.1 Isolation Forest Anomaly Score (`anomaly_score`, `is_anomaly`)
- **Definition:** Continuous score from `IsolationForest.decision_function(X)` indicating how isolated (unusual) a check's multivariate timing/failure profile is compared to historical baseline.
- **Required DB Fields:** `model_predictions.anomaly_score`, `model_predictions.is_anomaly`, `model_predictions.model_version`.
- **Collection Method:** Post-sweep ML inference job (`websentinel/ml/`).
- **Interpretation:** Negative decision-function scores (`is_anomaly = 1`) indicate behavior deviating from normal diurnal/latency patterns.
- **Limitations:** Unsupervised—anomalies are statistical deviations, not guaranteed outages; requires 7–14 days of baseline data to avoid false alarms.

### 4.2 Failure Probability (`failure_probability`) & Forecasted Latency (`predicted_ms`)
- **Definitions:**
  - `failure_probability` (`0.0 – 1.0`): Conditional supervised Random Forest probability of an incident within horizon $H$ (active only after sufficient labeled incidents exist).
  - `predicted_ms`: Time-series forecasted `total_ms` for `+1h` / `+6h` / `+24h`.
- **Required DB Fields:** `model_predictions.failure_probability`, `model_predictions.predicted_ms`, `model_predictions.forecast_horizon`.
- **Limitations:** Neither metric is populated until sufficient historical data and walk-forward validation thresholds are met.
