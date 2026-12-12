# WebSentinel 2.0 — Dual Database Backend Architecture

- **Git Branch:** `feature/neon-postgresql-render-deployment`
- **Starting `main` Commit:** `be490f2685ce3b782f189d90ecf51737f102a1ec` (`be490f2`)

---

## 1. Environment-Based Selection (`websentinel/config.py`)

`Settings.from_env()` reads `WEBSENTINEL_DATABASE_URL` or `DATABASE_URL`:
- **When unset (Local Development):** `cfg.db_target` returns `cfg.db_path` (`Path`, default `sentinel.db`), using `sqlite3` with WAL mode (`PRAGMA journal_mode = WAL;`), `PRAGMA foreign_keys = ON;`, and `PRAGMA busy_timeout = 5000;`.
- **When set to `postgresql://...` or `postgres://...` (Cloud / Render):** `cfg.db_target` returns `cfg.database_url`, routing all repository, scheduler, analytics, alerting, incident, ML, dataset, and API operations through `psycopg` 3 + `psycopg_pool`.

---

## 2. Connection Pooling & Transaction Lifecycle (`websentinel/db.py`)

- **Pool Configuration:** `psycopg_pool.ConnectionPool(conninfo=dsn, min_size=1, max_size=5, open=True, kwargs={"row_factory": dict_row, "autocommit": False})`.
  - Sized (`max_size=5`) to match `WEBSENTINEL_MAX_WORKERS=4` and stay within Render Free's **512 MB RAM** limit while leveraging Neon's server-side PgBouncer pooler (up to 10,000 pooled connections).
- **Transactions:** `with get_connection(db_target) as conn:` commits on clean exit, rolls back on any exception, and returns the connection to the pool.
- **Graceful Shutdown:** FastAPI's `lifespan` `finally:` block stops `SweepScheduler` and calls `close_all_pools()`.

---

## 3. Shared Query Layer Without Business Logic Duplication

All 10 SQL-using modules (`storage.py`, `migrations.py`, `alerts.py`, `incidents.py`, `dataset.py`, `external.py`, `analytics.py`, `ml.py`, `assistant.py`, `assessor.py`) share a single codebase:
- `PgConnectionWrapper` & `PgCursorWrapper` normalize `execute()`, `executemany()`, `executescript()`, `rowcount`, and `DbRow` (supporting both `row["col"]` and `row[0]`).
- `insert_returning_id(conn, sql, params)` abstracts `cur.lastrowid` (SQLite) vs. `INSERT ... RETURNING id` (PostgreSQL).
- `row_values(row)` abstracts `tuple(sqlite3.Row)` vs. `tuple(DbRow.values())` for CSV exports.
- `get_due_targets()` is the only dialect-branched query (`julianday()` on SQLite vs. `EXTRACT(EPOCH FROM ...)` on PostgreSQL).
