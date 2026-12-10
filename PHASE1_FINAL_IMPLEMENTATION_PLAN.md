# WebSentinel 2.0 — Phase 1 Final Implementation Plan

> **Status:** Final Pre-Implementation Blueprint (Awaiting Explicit User Approval).  
> **Constraint:** No existing application code, tests, dependencies, or `sentinel.db` have been modified.

---

## 1. Executive Summary

WebSentinel 1.0 is a working, zero-dependency Python 3.11 monitor (`app.py`, 64 lines; `index.html`, 4 lines; `sentinel.db` with 36 historical rows across 12 hardcoded HTTPS sites). Upgrading to **WebSentinel 2.0** transforms it into a modular, safe, multi-target Website Reliability, Performance Analytics, and Predictive Monitoring Platform.

**Phase 1** establishes the non-breaking technical foundation:
- Modular `websentinel/` Python package using **FastAPI + Uvicorn** (`127.0.0.1:8767`).
- Normalized **7-table SQLite schema** with `WAL` mode, `foreign_keys=ON`, `busy_timeout=5000`, and explicit connection closing.
- Automated, transactional migration of legacy `sentinel.db` v1 data with a pre-migration `.bak` backup and row-count verification.
- Full backward compatibility for `index.html` (`/`, `/api`, `/check`, `/report.csv`) plus `/healthz` and read-only `GET /api/v2/targets`.
- Comprehensive unit and API test suite.

---

## 2. Existing System Assessment (WebSentinel 1.0)

- **Entrypoint:** `START_WINDOWS.bat` $\rightarrow$ `python app.py` (`ThreadingHTTPServer` on `127.0.0.1:8767`).
- **Probing:** `probe(site)` runs `urllib.request.urlopen()` (10s timeout) and a separate port-443 TLS check (5s timeout) via `ThreadPoolExecutor(max_workers=6)` every 300s (`loop()`).
- **Database:** `sentinel.db` currently has 1 table (`checks(id, site, ts, code, ms, ok, error, tls_days)`) with 36 rows and 1 index (`idx(site, id)`). Connections via `with db() as c:` are not explicitly closed.
- **Frontend:** `index.html` polls `GET /api` every 4 seconds and replaces DOM via `innerHTML`.
- **Tests:** `tests/test_app.py` has 5 passing `unittest` cases using mocks and temporary SQLite DBs.

---

## 3. Issues Discovered During Cross-Document Review

| # | Issue | Where It Appears | Why It Matters | Recommended Solution |
| :--- | :--- | :--- | :--- | :--- |
| 1 | **Database Schema Drift (6 vs. 7 Tables)** | `DESIGN.md`, `DECISION_LOG.md`, `PHASE1_IMPLEMENTATION_PLAN.md` (6 tables) vs. `PRODUCT_REQUIREMENTS.md` & `METRIC_DICTIONARY.md` (`target_assessments`, `checks.resolved_ip`, `checks.tls_issuer`) | Implementing only 6 tables would force an immediate schema change in Phase 2/3 for Website Intelligence & Security Centre. | Standardize on the **7-table schema** (`target_assessments` + `checks.resolved_ip`, `checks.tls_issuer`) in Phase 1 DDL. |
| 2 | **Phase Numbering Drift** | `DESIGN.md` / `DECISION_LOG.md` (6 phases) vs. `UPDATED_ROADMAP.md` (7 phases) | Causes ambiguity on whether Target CRUD & Dashboard 2.0 belong to Phase 3/5 or Phase 2/3/4. | Standardize on `UPDATED_ROADMAP.md`: **Phase 1 (Foundation)**, **Phase 2–4 (Core MVP)**, **Phase 5 (Advanced)**, **Phase 6–7 (Future AI)**. |
| 3 | **Target CRUD vs. SSRF Boundary** | `PHASE1_IMPLEMENTATION_PLAN.md` (read-only `GET /api/v2/targets` in Phase 1) vs. `PRODUCT_REQUIREMENTS.md` (full CRUD) | Enabling `POST /api/v2/targets` without SSRF/private-IP/redirect validation creates an immediate security vulnerability. | Keep **read-only `GET /api/v2/targets` in Phase 1**; ship write CRUD (`POST`/`PATCH`/`DELETE`) in **Phase 2** together with SSRF validation. |
| 4 | **DNS `MX`/`NS` Dependency Gap** | `PRODUCT_REQUIREMENTS.md` §2B mentions `dnspython` or DoH, absent from `DECISION_LOG.md` stack table | `socket.getaddrinfo` only resolves `A`/`AAAA`; `MX`/`NS` fails without a DNS library or DoH client. | Use `socket.getaddrinfo` (`A`/`AAAA`) in Phase 2 and add `dnspython` (or HTTPS DoH) in Phase 2/3 for `target_assessments`. |
| 5 | **Incident Status Naming Mismatch** | `UI_UX_DESIGN.md` §2.8 (`Closed`) vs. `DESIGN.md` & `DECISION_LOG.md` (`'open' \| 'acknowledged' \| 'resolved'`) | API/DB state filtering would fail if frontend sends `closed` instead of `resolved`. | Standardize DB/API enum on `'open' \| 'acknowledged' \| 'resolved'` everywhere. |
| 6 | **Dangerous Ports & Rate-Limit Gaps** | `PRODUCT_REQUIREMENTS.md` §5 covered private IPs/redirects, but did not explicitly restrict dangerous non-web ports (e.g., `22`, `25`, `3306`) or `POST /check` cooldowns. | User-submitted URLs like `http://example.com:22` can probe non-HTTP services. | Restrict default allowed ports to `80` and `443` (or explicit safe allowlist) and enforce `POST /check` cooldown in Phase 2. |

---

## 4. Finalized MVP Scope

| Feature | Phase | Rationale |
| :--- | :--- | :--- |
| Modular Python backend, FastAPI + Uvicorn, SQLite WAL, 7-table schema, v1 migration, `/`, `/api`, `/check`, `/report.csv`, `/healthz`, `GET /api/v2/targets`, unit/API tests | **Phase 1 – Foundation** | Zero-regression technical base required before adding new features |
| Add/edit/remove/pause/resume websites (`targets` CRUD) + SSRF/port/redirect protections | **Phase 2 – Core MVP** | Essential user-facing feature; must ship with SSRF controls |
| Initial website assessment (`POST /api/v2/targets/assess`) + `target_assessments` | **Phase 2 – Core MVP** | Gives immediate value when a user adds a URL |
| Decomposed timings (`dns_ms`, `tcp_ms`, `tls_ms`, `ttfb_ms`, `total_ms`), SSL details & expiry warnings | **Phase 2 – Core MVP** | Core reliability & security telemetry |
| Incident detection, confirmation retries, recovery tracking (`MTTR`/`MTBF`), alert rules | **Phase 2 – Core MVP** | Turns raw check failures into actionable incidents |
| Interactive Dashboard 2.0 (Overview, Websites, Website Details, Security Centre, Incidents, Performance Analytics percentiles/uptime, Reports/CSV) | **Phase 2 (UI Milestone) – Core MVP** | Delivers the interactive SaaS observability UI |
| RIPE Atlas & HTTP Archive integration (`network_measurements` + Network Intelligence view) | **Advanced** | External network correlation; not required for core single-host monitoring |
| Isolation Forest anomaly detection, Time-Series Forecasting, Random Forest, AI Website Assistant (Ollama) | **Future** | Requires 7–14+ days of clean historical telemetry (and labeled incidents for RF) |

---

## 5. Final Architecture

- **Backend:** Modular `websentinel/` package served by **FastAPI + Uvicorn** on `127.0.0.1:8767`.
- **Database:** **SQLite** (`sentinel.db`) with `WAL` mode, `foreign_keys=ON`, `busy_timeout=5000`, and short-lived, explicitly closed connections.
- **Scheduler:** `SweepScheduler` using `threading.Lock` (non-blocking acquire) + `ThreadPoolExecutor(max_workers=6)` managed by FastAPI `lifespan`.
- **Frontend:** Preserved `index.html` in Phase 1; upgraded in Core MVP UI milestone to modular HTML/CSS/Vanilla ES Modules + Chart.js.

---

## 6. Project Folder Structure

```text
WebSentinel/
├── app.py                              # Thin entrypoint -> websentinel.server:main()
├── index.html                          # Preserved v1 UI (served at GET /)
├── START_WINDOWS.bat                   # Preserved Windows launcher
├── requirements.txt                    # fastapi, uvicorn, httpx
├── sentinel.db                         # SQLite DB (WAL mode)
├── websentinel/
│   ├── __init__.py
│   ├── config.py                       # Settings & DEFAULT_SITES
│   ├── storage.py                      # WAL connection context manager & repositories
│   ├── migrations.py                   # 7-table DDL, user_version, v1 -> v2 migration
│   ├── prober.py                       # v1-compatible prober (extended in Phase 2)
│   ├── scheduler.py                    # SweepScheduler (lock, thread pool, loop)
│   └── server.py                       # FastAPI app, lifespan, routes
└── tests/
    ├── __init__.py
    ├── test_app.py                     # Preserved v1 tests
    ├── test_storage.py                 # DB WAL, FK, connection close, snapshot tests
    ├── test_migrations.py              # Fresh init + v1 migration + backup tests
    └── test_api.py                     # FastAPI endpoint contract & security tests
```

---

## 7. Finalized Database Schema (SQLite + WAL)

### 7.1 Tables, Keys, Constraints & Indexes
*(Full SQL DDL as defined in Section 3 of the previous draft — 7 tables: `targets`, `checks`, `target_assessments`, `incidents`, `alerts`, `network_measurements`, `model_predictions`, with `ON DELETE CASCADE` on `target_id`, `ON DELETE SET NULL` on `trigger_check_id`/`incident_id`/`check_id`, and 7 composite indexes on `(target_id, checked_at)`, `(checked_at)`, `(target_id, assessed_at)`, `(status, started_at)`, `(target_id, status)`, `(delivery_status, created_at)`, and `(target_id, model_name, predicted_at)`.)*

### 7.2 WAL Configuration, Concurrency & Retention
- **WAL & Pragmas:** Every connection executes `PRAGMA foreign_keys = ON; PRAGMA journal_mode = WAL; PRAGMA busy_timeout = 5000;`.
- **Concurrency:** `WAL` allows concurrent FastAPI `GET` reads while `SweepScheduler` writes. Write transactions are kept short and serialized via `SweepScheduler` lock.
- **Retention Policy:** Raw `checks` and `model_predictions` retained for 30–90 days (scheduled pruning in Phase 2+); `incidents` and `alerts` retained indefinitely.

---

## 8. Migration Strategy & Verification Procedure

1. **Detection:** `init_db()` checks `PRAGMA user_version`. If `0` and `checks` has column `site` without `target_id`, legacy v1 mode is triggered.
2. **Backup:** Copy `sentinel.db` $\rightarrow$ `sentinel.db.bak.<UTC_YYYYMMDDTHHMMSS>` before any schema change.
3. **Migration (Single Transaction):**
   - Create `targets` and seed `DEFAULT_SITES` + all distinct `site` values from legacy `checks` (`INSERT OR IGNORE`).
   - `ALTER TABLE checks RENAME TO checks_legacy_v1;`
   - Create normalized `checks` and remaining tables/indexes.
   - Insert all rows from `checks_legacy_v1` into `checks` joining `targets` on `url = site` (`sweep_id = 'legacy-v1'`, `is_retry = 0`).
4. **Verification Procedure:**
   - Assert `COUNT(checks) == COUNT(checks_legacy_v1)` and `SELECT COUNT(*) FROM checks WHERE target_id IS NULL == 0`.
   - Retain `checks_legacy_v1` during Phase 1 as an extra rollback safety net.
   - Commit and set `PRAGMA user_version = 1`.

---

## 9. API Specification (Phase 1 + Full MVP Contract)

### 9.1 Phase 1 Endpoints (Implemented in Phase 1)
- `GET /`: Returns `index.html` (`200 text/html`; `500` if missing).
- `GET /api`: Returns `{"sites": [...], "hours": [...], "incidents": [...], "running": bool}` (`200 application/json`).
- `POST /check`: Triggers background sweep if idle; returns `{}` (`200 application/json`).
- `GET /report.csv`: Streams CSV (`site,UTC timestamp,HTTP code,response ms,success,error,TLS days`) with formula-injection neutralization (`200 text/csv`).
- `GET /healthz`: Returns `{"status": "ok", "db": "ok", "schema_version": 1, "running": bool}` (`200` or `503` if DB fails).
- `GET /api/v2/targets`: Optional `?enabled=true|false`; returns `{"targets": [...]}` (`200`; `422` on invalid param).

### 9.2 Phase 2+ MVP Endpoints (Target Contract for UI_UX_DESIGN.md)
- **Overview & Live:** `GET /api/v2/overview?range=24h` $\rightarrow$ `{kpis, uptime_series, open_incidents, leaderboard}`.
- **Website CRUD & Assessment:**
  - `POST /api/v2/targets` (JSON `{name, url, method, interval_sec, timeout_sec, expected_status, expected_keyword, retry_count, tls_warn_days, enabled}`) $\rightarrow$ `201 {target}`; `400`/`422` on SSRF/invalid URL; `409` on duplicate URL.
  - `POST /api/v2/targets/assess` (JSON `{url}`) $\rightarrow$ `200 {status_code, timings, resolved_ip, tls, security_headers, dns}` (no DB write).
  - `GET /api/v2/targets/{id}?range=24h`, `PATCH /api/v2/targets/{id}`, `DELETE /api/v2/targets/{id}`, `POST /api/v2/targets/{id}/check`, `GET /api/v2/targets/{id}/checks?limit=100`. (`404` if missing).
- **Analytics & Network:** `GET /api/v2/analytics/performance?target_ids=1,2&range=7d`, `GET /api/v2/network/{target_id}?range=24h`.
- **Incidents & Security:** `GET /api/v2/incidents?status=open`, `POST /api/v2/incidents/{id}/acknowledge`, `POST /api/v2/incidents/{id}/resolve`, `GET /api/v2/security/overview`, `POST /api/v2/security/scan/{target_id}`.
- **Reports:** `GET /api/v2/reports/summary?start=&end=`, `GET /api/v2/reports/export?format=csv|json`.

---

## 10. File-by-File Implementation Plan

- **Preserve Untouched:** `index.html`, `START_WINDOWS.bat`, `LICENSE`, `.gitignore`, `README.md`, `sentinel.db` (backed up before migration).
- **Create:**
  - `websentinel/__init__.py`
  - `websentinel/config.py`: `Settings` + `DEFAULT_SITES`.
  - `websentinel/storage.py`: `get_connection()`, `get_targets()`, `insert_checks()`, `get_snapshot()`, `get_csv_rows()`.
  - `websentinel/migrations.py`: `init_db()` (7-table DDL + v1 migration + backup).
  - `websentinel/prober.py`: `probe_target()` (v1 HTTP + TLS logic).
  - `websentinel/scheduler.py`: `SweepScheduler` (`Lock`, `ThreadPoolExecutor(6)`, `loop()`).
  - `websentinel/server.py`: FastAPI app + `lifespan` + Phase 1 routes.
  - `tests/test_storage.py`, `tests/test_migrations.py`, `tests/test_api.py`.
- **Modify:**
  - `requirements.txt`: Add `fastapi`, `uvicorn`, `httpx`.
  - `app.py` (at final Phase 1 cutover): Thin wrapper invoking `websentinel.server:main()`.

---

## 11. Security Requirements

- **Phase 1:** Bind strictly to `127.0.0.1:8767`; neutralize CSV formula injection (`=`, `+`, `-`, `@`, `\t`, `\r` prefixed with `'`) in `/report.csv`; keep secrets/DBs excluded via `.gitignore`.
- **Phase 2 Mandatory Gates (Before Target Write CRUD):**
  - **URL & Port Validation:** Allow `http`/`https` only; reject embedded credentials; restrict ports to `80`/`443` by default.
  - **SSRF & Metadata Blocking:** Resolve DNS pre-connect and block `is_private`, `is_loopback` (`127.0.0.0/8`, `::1`), `is_link_local` (`169.254.0.0/16` cloud metadata), `is_multicast`, `is_reserved`, `is_unspecified`.
  - **DNS Rebinding & Redirects:** Connect to validated IP with `Host`/SNI preserved; disable blind redirects and re-validate every `3xx` `Location` hop (max 5 hops).
  - **Resource Caps:** Timeouts (`<= 5s` connect/TLS, `<= 15s` total), max response body (`1–2 MB`), min interval (`>= 60s`), `max_workers <= 10`, manual check cooldown.
- **External vs. Internal Boundary:** Never claim external URL probes can read server CPU, RAM, DB query time, or internal logs.

---

## 12. Testing Strategy

- `tests/test_storage.py`: WAL mode, `foreign_keys=ON` (`IntegrityError`), connection closing, `LAG()` incident-start parity.
- `tests/test_migrations.py`: Fresh 7-table init + 12 seeded targets; legacy v1 migration (`.bak` created, 100% rows migrated, idempotent re-run).
- `tests/test_api.py`: FastAPI `TestClient` tests for `/`, `/api`, `/check`, `/report.csv` (CSV injection), `/healthz`, `/api/v2/targets`, `404`.
- `tests/test_app.py`: Existing v1 tests remain green.

---

## 13. Rollback Strategy

1. Stop Uvicorn/FastAPI process.
2. Restore `sentinel.db.bak.<timestamp>` $\rightarrow$ `sentinel.db`.
3. Run `git checkout -- app.py requirements.txt`.
4. Launch `python app.py` to restore WebSentinel 1.0 immediately.

---

## 14. Phase 1 Acceptance Criteria

1. `python -m unittest discover -s tests -v` passes 100% of unit and API tests.
2. Existing `sentinel.db` (36 rows) migrates cleanly with a `.bak` copy and zero data loss.
3. `index.html` loads at `http://127.0.0.1:8767/` and displays live data from `/api` without frontend changes.
4. `GET /healthz` returns `{"status": "ok", "db": "ok", "schema_version": 1, ...}`.

---

## 15. Phase 1 Completion Checklist

- [ ] `.venv` created and `fastapi`, `uvicorn`, `httpx` installed.
- [ ] `websentinel/` modules (`config`, `storage`, `migrations`, `prober`, `scheduler`, `server`) implemented.
- [ ] `tests/test_storage.py`, `tests/test_migrations.py`, `tests/test_api.py`, `tests/test_app.py` all passing.
- [ ] `app.py` switched to thin FastAPI entrypoint and verified with `START_WINDOWS.bat`.
- [ ] `sentinel.db` backed up and migrated cleanly to `user_version = 1` in WAL mode.

---

## 16. Decisions Requiring User Approval

1. **Approve the finalized 7-table schema** (including `target_assessments` and `checks.resolved_ip`/`tls_issuer` in Phase 1 DDL).
2. **Approve the Phase 1 vs. Phase 2 boundary** (read-only `GET /api/v2/targets` in Phase 1; write CRUD + SSRF controls in Phase 2).
3. **Approve adding `fastapi`, `uvicorn`, and `httpx` to `requirements.txt`** inside a local `.venv`.
