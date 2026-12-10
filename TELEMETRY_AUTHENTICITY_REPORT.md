# WebSentinel 2.0 — Telemetry Authenticity Report

## 1. Pipeline Inspection
Audited `targets` $\rightarrow$ `SweepScheduler` $\rightarrow$ `probe_target_detailed()` $\rightarrow$ `insert_checks()` $\rightarrow$ `analytics.py` $\rightarrow$ `static/js/app.js`:
- **Independent Probing Confirmed:** Each target is probed independently in `ThreadPoolExecutor` via `probe_target_detailed()`, creating a fresh `check` dict with its own `target_id`, `resolved_ip`, `response_bytes`, and timestamps. Zero measurement objects are shared or copied between targets, and zero frontend values are hardcoded.
- **Failed Check Handling Confirmed:** `NULL_TOT_ON_UP = 0`, `ZERO_TOT_ON_FAIL = 0`. Failed probes store `total_ms = NULL` and are excluded from latency averages and percentiles.

## 2. Root Cause of Identical `total_ms` Values Across Unrelated Websites
Direct SQL inspection revealed multiple targets sharing exact `total_ms` values (`500.0`, `1172.0`, `578.0`, `375.0`, `281.0`, `453.0`, `437.0`, `297.0`, `359.0`, `750.0`).
- **Root Cause:** Every one of those numbers is a multiple of **15.625 ms** (`18×15.625=281`, `24×15.625=375`, `32×15.625=500`, `48×15.625=750`, `75×15.625=1172`). On Windows, Python's `time.monotonic()` uses `GetTickCount64()`, which has a **15.625 ms (64 Hz) coarse timer resolution**, quantizing concurrent probes into identical buckets.
- **Fix Implemented:** Replaced `time.monotonic()` with `time.perf_counter()` (Windows `QueryPerformanceCounter`, sub-microsecond resolution) across all timing phases (`dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`) in `websentinel/prober.py`.

## 3. Identical Timestamps Investigation
- `DUP_EXACT_TS` showed 12 checks sharing `2026-12-10T02:57:49.746..748Z`. That occurred during a single sandboxed test sweep where `getaddrinfo` failed instantaneously across all 12 targets within 2 ms.
