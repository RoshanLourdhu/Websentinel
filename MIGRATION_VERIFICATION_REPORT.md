# WebSentinel 2.0 — Migration & Verification Report

- **Git Branch:** `feature/neon-postgresql-render-deployment`
- **Starting `main` Commit:** `be490f2685ce3b782f189d90ecf51737f102a1ec` (`be490f2`)
- **Backup Reference:** `backup/main-be490f2`
- **Original `sentinel.db` SHA-256:** `193F02D91B0F20E52EBEF342A06A5CC7D2109CDBB9FAACB3059D5E47C9AD9A97` (verified unmodified)
- **Timestamped Backup:** `sentinel.db.bak.20261212T110001Z` (gitignored)

---

## 1. Dry-Run Migration Audit (`scripts/migrate_sqlite_to_postgres.py --dry-run`)

- **Source Schema Version:** `4`
- **Verified Row Counts:** `targets: 18`, `checks: 2307`, `checks_legacy_v1: 36`, `alerts: 80`, `alert_rules: 9`, `incidents: 12`, `target_assessments: 4`, `app_settings: 3`, `external_source_status: 4`, `tranco_catalog: 100`, `ai_interactions: 8`, `model_predictions: 0`, `network_measurements: 0`, `notification_channels: 0`.
- `checks_legacy_v1` (36 rows) is a legacy v1 SQLite archive table and is intentionally excluded from PostgreSQL migration.

---

## 2. Automated Test & Live Startup Verification

- **Full Suite (`unittest discover -s tests -p "test_*.py" -v`):**
  - **59 tests run: 55 passed, 4 errored** (zero failures).
  - **Mocked PostgreSQL + Dual-DB Suite (`tests/test_postgresql_backend.py`):** **7/7 passed**.
  - **SQLite Application Suite:** **48/48 non-ML tests passed**; **4 ML tests errored** (`test_advanced_intelligence.py` ×2, `test_benchmark_ml.py` ×2) because local Windows Application Control (WDAC) blocks `sklearn\ensemble\_hist_gradient_boosting\_binning.cp311-win_amd64.pyd`.
  - **Live PostgreSQL Integration Tests:** **Not executed** (Neon `DATABASE_URL` not yet provisioned; Windows WDAC also blocks `psycopg_binary`'s `pq.pyd` locally, whereas Linux containers on Render load both `psycopg_binary` and `sklearn` normally).
- **Live SQLite Historical-Data Startup (`WEBSENTINEL_READ_ONLY_DEMO=true` on a copy of `sentinel.db`):**
  - `GET /healthz` → `200 OK` (`backend: "sqlite"`, `schema_version: 4`, `registered_jobs: 18`).
  - Verified `GET /`, `/api/v2/dashboard`, `/api/v2/targets`, `/api/v2/targets/{id}/details`, `/api/v2/alerts`, `/api/v2/incidents`, `/api/v2/reports/summary`, and `POST /api/v2/targets` (`403 Forbidden` read-only demo protection).

---

## 3. Remaining Blockers Before Cloud Deployment

1. **Neon PostgreSQL Free Project Not Yet Created:** Requires user to create a Neon project at https://neon.tech/ and provide `DATABASE_URL` as a Render Secret Environment Variable (or locally for the one-time migration run).
2. **Live Migration & Live PG Verification:** Run `python scripts/migrate_sqlite_to_postgres.py` once `DATABASE_URL` is available.
3. **GitHub Push & Render Deploy:** Reserved for Prompt 2 after your approval.
