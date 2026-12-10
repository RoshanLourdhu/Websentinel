# WebSentinel 2.0 — Phase 1 Implementation Plan

> **Phase:** Phase 1 — Core Refactoring and Normalized Database  
> **Status:** Implementation Plan (Awaiting Approval — No code or database changes made yet)  
> **Reference Documents:** [DESIGN.md](DESIGN.md), [DECISION_LOG.md](DECISION_LOG.md)

---

## 1. File Disposition & Proposed Folder Structure

### 1.1 Existing Files: Retain, Modify (At Cutover), or Leave Untouched

| Path | Action | Notes |
| :--- | :--- | :--- |
| `index.html` | **Retain untouched** | Served by FastAPI `GET /` without breaking existing UI |
| `START_WINDOWS.bat` | **Retain untouched** | Still invokes `python app.py` |
| `LICENSE`, `.gitignore`, `README.md` | **Retain** | Update `README.md` only after Phase 1 cutover if needed |
| `sentinel.db` | **Retain & Back Up** | Never overwritten; migrated in-place only after creating a timestamped `.bak` copy |
| `requirements.txt` | **Modify (Phase 1)** | Add `fastapi` and `uvicorn` (and `httpx` for FastAPI `TestClient` tests if used) |
| `app.py` | **Modify at Cutover** | Converted to thin entrypoint calling `websentinel.server:main()` on `127.0.0.1:8767` |
| `tests/test_app.py` | **Retain / Adapt** | Keep existing behavioral coverage passing against new modules |

### 1.2 Proposed Modular Python Structure

```text
WebSentinel/
├── app.py                        # Thin compatibility entrypoint (runs uvicorn on 127.0.0.1:8767)
├── index.html                    # Existing frontend (unchanged in Phase 1)
├── START_WINDOWS.bat             # Existing Windows launcher (unchanged)
├── requirements.txt              # fastapi, uvicorn
├── sentinel.db                   # SQLite database (WAL mode after Phase 1 migration)
├── websentinel/
│   ├── __init__.py
│   ├── config.py                 # Settings dataclass (host, port, db_path, interval, timeouts, DEFAULT_SITES)
│   ├── storage.py                # SQLite WAL connection context manager & repository queries
│   ├── migrations.py             # Schema DDL, PRAGMA user_version tracking, v1 -> v2 checks migration
│   ├── prober.py                 # Existing probe logic refactored into module (decomposed in Phase 2)
│   ├── scheduler.py              # Thread-safe sweep lock, background loop, and on-demand sweep trigger
│   └── server.py                 # FastAPI app, lifespan startup/shutdown, v1-compatible + v2 endpoints
└── tests/
    ├── __init__.py
    ├── test_app.py               # Existing tests
    ├── test_storage.py           # Connection manager, WAL mode, FK enforcement, repository tests
    ├── test_migrations.py        # Fresh DB init + v1-to-v2 legacy checks migration tests
    └── test_api.py               # FastAPI endpoint compatibility & /healthz tests
```

---

## 2. Module Responsibilities

| Module | Responsibility |
| :--- | :--- |
| `websentinel/config.py` | Centralizes `Settings` (env-overridable `WEBSENTINEL_HOST`, `WEBSENTINEL_PORT`, `WEBSENTINEL_DB_PATH`, `WEBSENTINEL_INTERVAL_SEC`) and `DEFAULT_SITES` (the 12 URLs from `app.py`). |
| `websentinel/storage.py` | Provides `get_connection(db_path)` context manager (explicit `.close()`, `WAL`, `foreign_keys=ON`, `busy_timeout=5000`) and CRUD/query helpers (`get_targets()`, `insert_checks()`, `get_snapshot()`, `get_csv_rows()`). |
| `websentinel/migrations.py` | Runs `init_db(db_path)`: creates the 6 normalized tables & indexes, detects legacy v1 `checks(site, ts, ...)` schema, creates a backup copy, migrates legacy rows into normalized `targets` + `checks`, and records `PRAGMA user_version = 1`. |
| `websentinel/prober.py` | Houses `probe_target(target)` (preserving existing HTTP + TLS check behavior in Phase 1 while returning structured check dicts ready for Phase 2 decomposed timings). |
| `websentinel/scheduler.py` | Manages `SweepScheduler` with non-blocking `threading.Lock`, `ThreadPoolExecutor(max_workers=6)`, `run_sweep()`, and daemon background loop with clean stop event. |
| `websentinel/server.py` | Defines the FastAPI application (`app = FastAPI(...)`), `lifespan` handler (runs `init_db`, starts/stops `SweepScheduler`, optionally opens browser), and routes. |
| `app.py` | Preserves `python app.py` and `START_WINDOWS.bat` entry point by calling `uvicorn.run(...)` on `127.0.0.1:8767`. |

---

## 3. SQLite Connection Management & Initialization

### 3.1 Connection Management (`websentinel/storage.py`)
- Every database operation acquires a connection via a `@contextmanager` helper:
  1. `conn = sqlite3.connect(db_path, timeout=20.0, check_same_thread=False)`
  2. `conn.row_factory = sqlite3.Row`
  3. `conn.execute("PRAGMA foreign_keys = ON;")`
  4. `conn.execute("PRAGMA journal_mode = WAL;")`
  5. `conn.execute("PRAGMA busy_timeout = 5000;")`
  6. `yield conn` $\rightarrow$ `conn.commit()` on success, `conn.rollback()` on exception, and **always `conn.close()` in `finally`** (fixing the unclosed connections in 1.0).

### 3.2 Initialization Sequence (`websentinel/migrations.py`)
1. Check `PRAGMA user_version`.
2. If `user_version == 0`:
   - Inspect `sqlite_master` and `PRAGMA table_info(checks)` to determine whether `sentinel.db` is **fresh** or **legacy v1** (has `checks.site`, lacks `checks.target_id`).
   - If legacy v1: create backup file `sentinel.db.bak.<UTC_YYYYMMDDTHHMMSS>` before any DDL.
   - Execute normalized DDL (`targets`, `checks`, `incidents`, `alerts`, `network_measurements`, `model_predictions` + indexes).
   - Seed `targets` from `DEFAULT_SITES` (and any distinct `site` values from legacy `checks`).
   - Migrate legacy `checks` rows if present.
   - Set `PRAGMA user_version = 1`.

---

## 4. Final Phase 1 SQL Schema

```sql
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS targets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    method TEXT NOT NULL DEFAULT 'GET',
    interval_sec INTEGER NOT NULL DEFAULT 300,
    timeout_sec INTEGER NOT NULL DEFAULT 10,
    expected_status INTEGER NOT NULL DEFAULT 200,
    expected_keyword TEXT,
    retry_count INTEGER NOT NULL DEFAULT 1,
    tls_warn_days INTEGER NOT NULL DEFAULT 30,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_id INTEGER NOT NULL,
    sweep_id TEXT,
    is_retry INTEGER NOT NULL DEFAULT 0,
    checked_at TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    is_up INTEGER NOT NULL,
    dns_ms REAL,
    tcp_ms REAL,
    tls_ms REAL,
    ttfb_ms REAL,
    total_ms REAL,
    redirect_count INTEGER,
    response_bytes INTEGER,
    tls_days_remaining INTEGER,
    tls_protocol TEXT,
    tls_cipher TEXT,
    error_type TEXT,
    error_message TEXT,
    FOREIGN KEY (target_id) REFERENCES targets(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    severity TEXT NOT NULL DEFAULT 'critical',
    started_at TEXT NOT NULL,
    resolved_at TEXT,
    duration_sec INTEGER,
    trigger_check_id INTEGER,
    summary TEXT,
    root_cause_hint TEXT,
    FOREIGN KEY (target_id) REFERENCES targets(id) ON DELETE CASCADE,
    FOREIGN KEY (trigger_check_id) REFERENCES checks(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_id INTEGER NOT NULL,
    incident_id INTEGER,
    alert_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT 'ui',
    message TEXT NOT NULL,
    delivery_status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    acknowledged_at TEXT,
    FOREIGN KEY (target_id) REFERENCES targets(id) ON DELETE CASCADE,
    FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS network_measurements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    vantage_point TEXT,
    country_code TEXT,
    asn INTEGER,
    rtt_min_ms REAL,
    rtt_avg_ms REAL,
    rtt_max_ms REAL,
    packet_loss_pct REAL,
    baseline_ttfb_ms REAL,
    measured_at TEXT NOT NULL,
    FOREIGN KEY (target_id) REFERENCES targets(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS model_predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_id INTEGER NOT NULL,
    check_id INTEGER,
    model_name TEXT NOT NULL,
    model_version TEXT NOT NULL,
    prediction_type TEXT NOT NULL,
    anomaly_score REAL,
    is_anomaly INTEGER,
    predicted_ms REAL,
    failure_probability REAL,
    forecast_horizon TEXT,
    predicted_at TEXT NOT NULL,
    FOREIGN KEY (target_id) REFERENCES targets(id) ON DELETE CASCADE,
    FOREIGN KEY (check_id) REFERENCES checks(id) ON DELETE SET NULL
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_checks_target_time ON checks(target_id, checked_at);
CREATE INDEX IF NOT EXISTS idx_checks_time ON checks(checked_at);
CREATE INDEX IF NOT EXISTS idx_incidents_status_time ON incidents(status, started_at);
CREATE INDEX IF NOT EXISTS idx_incidents_target_status ON incidents(target_id, status);
CREATE INDEX IF NOT EXISTS idx_alerts_status_time ON alerts(delivery_status, created_at);
CREATE INDEX IF NOT EXISTS idx_predictions_target_model_time ON model_predictions(target_id, model_name, predicted_at);
```

---

## 5. Legacy Data Migration Strategy (1.0 $\rightarrow$ 2.0)

### 5.1 Migration Steps (Inside Single Transaction After Backup)
1. **Backup:** Copy `sentinel.db` to `sentinel.db.bak.<timestamp>`.
2. **Create `targets` & Seed:** Insert distinct `site` values from legacy `checks` plus `DEFAULT_SITES` using `INSERT OR IGNORE`. Derive `name` from `urlparse(url).hostname`.
3. **Rename Legacy Table:** `ALTER TABLE checks RENAME TO checks_legacy_v1;`
4. **Create Normalized `checks` & Indexes.**
5. **Transform & Copy Rows:**
   ```sql
   INSERT INTO checks (
       target_id, sweep_id, is_retry, checked_at, status_code, is_up,
       total_ms, tls_days_remaining, error_message
   )
   SELECT
       t.id, 'legacy-v1', 0, l.ts, l.code, l.ok,
       l.ms, l.tls_days, l.error
   FROM checks_legacy_v1 l
   JOIN targets t ON t.url = l.site
   ORDER BY l.id;
   ```
6. **Verify Count:** Assert `SELECT COUNT(*) FROM checks` equals `SELECT COUNT(*) FROM checks_legacy_v1`. Retain `checks_legacy_v1` during Phase 1 as an extra safety net (or drop only in a later cleanup migration).

### 5.2 Backward Compatibility During Migration
- Existing `app.py` and `index.html` continue working untouched while `websentinel/` is built and unit-tested against temporary databases.
- At cutover, FastAPI serves `GET /` (`index.html`), `GET /api`, `POST /check`, and `GET /report.csv` with **identical response schemas**, so `index.html` requires zero edits in Phase 1.

---

## 6. FastAPI Application & API Design (`websentinel/server.py`)

| Method | Path | Compatibility | Behavior |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | v1 Compatible | Returns `index.html` (`HTMLResponse`) |
| `GET` | `/api` | v1 Compatible | Queries `targets` + `checks` (using `LAG(is_up)` window function for incident starts) and returns `{sites, hours, incidents, running}` |
| `POST` | `/check` | v1 Compatible | Triggers `scheduler.trigger_sweep()` in background and returns `{}` |
| `GET` | `/report.csv` | v1 Compatible | Streams CSV (`site,UTC timestamp,HTTP code,response ms,success,error,TLS days`) with CSV formula-injection neutralization |
| `GET` | `/healthz` | **New (Phase 1)** | Returns `{"status": "ok", "db": "ok", "schema_version": 1, "running": bool}` |
| `GET` | `/api/v2/targets` | **New (Phase 1)** | Lists configured targets from `targets` table |

---

## 7. Testing Strategy

1. **`tests/test_storage.py`**
   - Verify `get_connection()` enables `WAL` mode and `foreign_keys = ON`, and closes connections on exit.
   - Verify FK constraint rejection (inserting `checks` with invalid `target_id` raises `sqlite3.IntegrityError`).
   - Verify `get_snapshot()` window-function incident detection matches v1 semantics.
2. **`tests/test_migrations.py`**
   - **Fresh DB test:** `init_db()` creates all 6 tables, indexes, `user_version = 1`, and seeds 12 `DEFAULT_SITES`.
   - **Legacy v1 migration test:** Create a v1 `checks(site, ts, code, ms, ok, error, tls_days)` DB with sample rows, run `init_db()`, verify backup file created, all rows preserved with accurate `target_id` mapping, and `init_db()` is idempotent on re-run.
3. **`tests/test_api.py`**
   - Test `/`, `/api`, `/check`, `/report.csv`, `/healthz`, `/api/v2/targets`, and `404` using FastAPI `TestClient` (or `urllib` against ephemeral server) with mocked network probes.
4. **Existing `tests/test_app.py`**
   - Keep passing throughout Phase 1.

---

## 8. Implementation Sequence

1. Update `requirements.txt` (`fastapi`, `uvicorn`) and install into a project virtual environment (`.venv/`, gitignored).
2. Create `websentinel/__init__.py` and `websentinel/config.py`.
3. Create `websentinel/storage.py` and `websentinel/migrations.py`, then write and pass `tests/test_storage.py` and `tests/test_migrations.py`.
4. Create `websentinel/prober.py` and `websentinel/scheduler.py`.
5. Create `websentinel/server.py`, then write and pass `tests/test_api.py`.
6. Update `app.py` as the thin entrypoint and verify `index.html` + `START_WINDOWS.bat` end-to-end against a test/migrated DB.

---

## 9. Risks & Rollback Strategy

| Risk | Mitigation | Rollback Strategy |
| :--- | :--- | :--- |
| **Migration fails mid-way on `sentinel.db`** | All DDL/DML wrapped in a transaction + pre-migration `.bak` copy | Delete/restore `sentinel.db` from `sentinel.db.bak.<timestamp>` and revert `app.py` via `git checkout -- app.py` |
| **JSON shape mismatch breaks `index.html`** | Automated contract test asserting exact keys in `GET /api` | Revert `app.py` to v1 `ThreadingHTTPServer` |
| **SQLite lock contention under FastAPI** | `WAL` mode + `busy_timeout=5000` + short transactions | Serialize writes through `scheduler` lock |
| **Missing `uvicorn`/`fastapi` in global Python** | Document `.venv` setup and update `START_WINDOWS.bat` only if needed | Run inside `.venv` or revert `requirements.txt` |
