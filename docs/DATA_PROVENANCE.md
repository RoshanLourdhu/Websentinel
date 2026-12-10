# Data Provenance & Measurement Integrity

WebSentinel 2.0 enforces a strict **NO FABRICATED DATA** policy across telemetry collection, external datasets, machine learning, and AI diagnostics.

## Live Telemetry Measurement (`websentinel/prober.py`)

Every check executes an independent probe per target using `time.perf_counter()` (Windows `QueryPerformanceCounter`, sub-microsecond resolution) rather than `time.monotonic()` (which previously caused `15.625 ms` quantized duplicates on Windows).

- **DNS Resolution Time (`dns_ms`)**: Measured around `socket.getaddrinfo()`.
- **TCP Connect Time (`tcp_ms`)**: Measured around pinned-IP `socket.create_connection()`.
- **TLS Handshake Time (`tls_ms`)**: Measured around `ssl.SSLContext.wrap_socket()` for HTTPS targets (`NULL` for plain HTTP).
- **TTFB & Total Time (`ttfb_ms`, `total_ms`)**: Measured via `httpx` streaming up to `max_response_bytes` (default 1 MB).
- **Null Handling**: Unavailable measurements (e.g., `tls_ms` on HTTP or failed probes) are stored as SQL `NULL`, never `0`.
- **Error Separation**: Failed probes record `is_up = 0` and an `error_category` (`dns_error`, `tcp_error`, `tls_error`, `timeout`, `http_error`, `ssrf_blocked`) and are excluded from latency percentiles.

## Provenance Separation

| Data Store / Source | Scope | Isolation Rule |
|---|---|---|
| `checks` (SQLite) | Live WebSentinel probes | Only real probes executed by `prober.py` / `scheduler.py` |
| `network_measurements` (SQLite) | External APIs (CrUX, RIPE Atlas, HTTP Archive, Tranco) | Explicitly tagged by `source`; never written to `checks` |
| `data/external/nab/` + `models/external_benchmark_nab.*` | `EXTERNAL_BENCHMARK_MODEL` | Strictly isolated from WebSentinel `targets`, `checks`, `incidents`, and `model_predictions` |
