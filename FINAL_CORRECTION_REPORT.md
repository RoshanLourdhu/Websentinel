# WebSentinel 2.0 — Final Functional Correction Report

**Branch:** `feature/data-authenticity-ml-demo`  
**Live Server:** `http://127.0.0.1:8767`

## 1. Issues Discovered & Audited

1. **Database & Telemetry Audit (`sentinel.db`):**
   - Examined **1,007** historical check records across **18** registered targets (`0` orphan `target_id` rows; `PRAGMA integrity_check = ok`; `PRAGMA foreign_key_check = []`).
   - Found **13** check records with `status_code = 301` marked `is_up = 0`: all 13 were multi-hop redirects where hop 1 returned `301` and hop 2 timed out (or hit DNS error), predominantly on dual-stack targets (`microsoft.com`, `cloudflare.com`) because `websentinel/prober.py` only attempted `validated.resolved_ips[0]` (often IPv6) rather than trying the remaining SSRF-validated IPs.
   - `websentinel/prober.py` raised `UnsafeTargetError` when exceeding `max_redirects`, misclassifying redirect loops as `ssrf_blocked`.
   - Frontend `fmt()` rendered missing values as `"—"` instead of `"N/A"`.
2. **Scheduler Health Reporting (`/healthz`):**
   - `/healthz` previously returned `running: false` even when the background scheduler was active, because `SweepScheduler.is_running` only checked `self._lock.locked()` (which is `True` only during the few seconds a sweep is executing).
3. **Network Intelligence (`renderNetwork`):**
   - `GET /api/v2/external/{target_id}` did not include `external_source_status` metadata, and the UI ignored `http_archive` results and lost sync feedback on re-render.
4. **Notification Settings (`websentinel/alerts.py`, `/api/v2/notifications`):**
   - Missing environment SMTP configuration status, direct SMTP test endpoint, alert rule toggles in Notification Settings, and notification delivery history (`pending` / `sent` / `failed` / `ui_only`).
5. **External Benchmark Analysis (`websentinel/benchmark_ml.py` & UI Section B):**
   - Lacked the full NAB time-series visualization (`series_preview`) and reproducible holdout anomaly predictions list (`holdout_predictions`).

## 2. Changes Implemented

- **Prober & Redirects (`websentinel/prober.py`):** Added `_connect_validated_ips()` to try all SSRF-validated resolved IPs on connection timeout/error (handling dual-stack IPv6/IPv4 safely) and `RedirectLimitError` (`error_type = "redirect_limit_exceeded"`).
- **Missing Value Display (`static/js/app.js`):** Updated `fmt()` to return `"N/A"` for `null`, `undefined`, and `""`.
- **Network Intelligence (`websentinel/external.py`, `static/js/app.js`):** Included `sources` status in `GET /api/v2/external/{target_id}`, rendered compact empty states with exact failure/unconfigured reasons, and displayed sync results via non-destructive toast notifications.
- **Notification Settings (`websentinel/alerts.py`, `websentinel/server.py`, `static/js/app.js`):** Added `get_smtp_env_status()` (never exposing `WEBSENTINEL_SMTP_PASSWORD`), `send_test_email()`, `list_notification_history()`, env-var SMTP fallback in `dispatch_to_channels()`, and UI controls for SMTP status, Test Email, alert rule toggles, and delivery history.
- **External Benchmark Analysis (`websentinel/benchmark_ml.py`, `static/js/app.js`):** Added `series_preview` (123 downsampled points) and `holdout_predictions` (75 reproducible holdout anomaly predictions), rendered an interactive NAB time-series chart and separate External Benchmark Anomaly History table, and added an explicit experimental/limitations notice.
- **Scheduler Verification (`websentinel/scheduler.py`, `websentinel/server.py`):** Added `is_scheduler_active`, `is_sweep_running`, and `get_status()` (`last_tick_at`, `last_sweep_at`, `last_sweep_duration_ms`, `last_sweep_targets`, `total_sweeps`), and exposed `scheduler` and `registered_jobs` in `/healthz`.

## 3. Test, Scheduler, Integrity & ML Status

- **Automated Tests:** **50/50 passing** (`.\.venv\Scripts\python.exe -m unittest discover -s tests -v`, `10.084s`), including `tests/test_phase_corrections.py`.
- **Playwright Browser Verification:** Verified `overview`, `websites`, `network`, `notifications`, and `ai` views with `0` console errors, `0` page errors, and `0` 5xx responses.
- **Scheduler Status:** `/healthz` reports `running: true`, `scheduler_active: true`, `registered_jobs: 18`, `total_sweeps: 7`; live `checks` table grew from `1,007` to `1,043` rows during verification.
- **Data Integrity:** `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = []`, `0` orphaned check rows.
- **ML Limitations:**
  - WebSentinel telemetry ML remains gated at `insufficient_data` until >= 7 observation days are collected.
  - External NAB Benchmark (`EXTERNAL_BENCHMARK_MODEL`, `nab-if-20261210T123908Z`) is experimental with modest holdout performance (`Precision: 0.3867`, `Recall: 0.1443`, `F1: 0.2101`) and is never applied to WebSentinel DNS/TCP/TLS/latency measurements.
