# WebSentinel 2.0 — Test Report

- **Command:** `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`
- **Environment:** Python 3.11.9 (`.venv` outside sandbox due to Windows AppControl blocking `.pyd` extensions inside sandbox).
- **Result:** **35/35 tests passed (`OK` in `6.401s`)**, `0` failures, `0` errors.

| Test Suite | Cases | Coverage |
| :--- | :---: | :--- |
| `tests/test_api.py` | 3 | Dashboard, static assets, `/healthz`, `/api`, `/check`, `/report.csv` formula escaping, `/api/v2/targets`, `404`/`422` |
| `tests/test_app.py` | 5 | Prober success/TLS/HTTP error/timeout, window-function incident starts, HTTP endpoints |
| `tests/test_migrations.py` | 2 | Fresh schema init, v1-to-v4 migration, `.bak` backup, idempotency |
| `tests/test_storage.py` | 3 | SQLite WAL mode, `foreign_keys=ON`, FK rejection, snapshot/CSV parity |
| `tests/test_security_and_targets.py` | 6 | SSRF, localhost/private/metadata/IPv4-mapped IPs, dangerous ports, DNS rebinding, redirect validation, Target CRUD |
| `tests/test_phase2_backend.py` | 5 | NULL timings on failure, paused target skipping, assessment, incident lifecycle + MTTR/MTBF, performance/network/security/reports APIs |
| `tests/test_alerts.py` | 2 | Alert generation, deduplication, ack/resolve, webhook 3-retry failure, email config validation |
| `tests/test_advanced_intelligence.py` | 4 | Readiness gates (`insufficient_data`), Isolation Forest + Forecasting on 15d/360-row data, external failure handling, Ollama fallback |
| `tests/test_final_integrations.py` | 5 | Ollama no-model/missing-model/inference/timeout/invalid-response, settings API, CrUX success/404, RIPE Atlas, Tranco top-100 |
