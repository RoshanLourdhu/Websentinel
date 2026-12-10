# WebSentinel 2.0 — ML Historical Data Availability Report

## 1. Historical Coverage Across Major Tables (Measured)

| Table | Total Records | Earliest Timestamp (UTC) | Latest Timestamp (UTC) | Coverage | Last 24h | Last 7d | Last 30d | Last 90d |
| :--- | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `checks` | **632** | `2026-12-08T07:13:05Z` | `2026-12-10T07:11:37Z` | ~2.0 days | 596 | 632 | 632 | 632 |
| `incidents` | **2** | `2026-12-10T02:57:49Z` | `2026-12-10T04:00:13Z` | < 1 day | 2 | 2 | 2 | 2 |
| `alerts` | **17** | `2026-12-10T04:10:30Z` | `2026-12-10T06:47:18Z` | < 1 day | 17 | 17 | 17 | 17 |
| `target_assessments` | **2** | `2026-12-10T02:35:04Z` | `2026-12-10T03:55:09Z` | < 1 day | 2 | 2 | 2 | 2 |
| `ai_interactions` | **6** | `2026-12-10T04:31:35Z` | `2026-12-10T06:54:43Z` | < 1 day | 6 | 6 | 6 | 6 |
| `tranco_catalog` | **100** | `2026-12-10T04:31:43Z` | `2026-12-10T04:31:43Z` | snapshot | 100 | 100 | 100 | 100 |
| `network_measurements` | **0** | — | — | — | 0 | 0 | 0 | 0 |
| `model_predictions` | **0** | — | — | — | 0 | 0 | 0 | 0 |

## 2. Data Quality & Gaps
- **Checks by Day:** `2026-12-08`: `36` checks (legacy v1 rows, `sweep_id='legacy-v1'`); `2026-12-09`: `0` checks (**missing observation day**); `2026-12-10`: `596` checks.
- **Average:** `~45.1` checks per target across `14` targets.
- **Duplicates / Bad Timestamps:** `0` duplicate `(target_id, checked_at)` pairs; `0` malformed/missing timestamps.
- **Legacy v1 Preservation:** All `36` legacy v1 checks are preserved in `checks` (and backed up in `checks_legacy_v1`).

## 3. ML Readiness Verdict & Protection
- **Configured Retention vs. Actual Coverage:** Configured manual prune default is `90` days (no auto-deletion); actual historical coverage is **~2.0 days** (`632` checks).
- **ML Readiness:** **Insufficient for production ML training** (Isolation Forest requires `>= 7` days & `>= 200` samples/target; Forecasting requires `>= 14` days & `>= 300` successful samples/target; Random Forest requires `>= 14` days & `>= 20` labeled incidents).
- **Data Protection:** `prune_old_records()` archives expired `checks` to `archives/checks_archive_<ts>.jsonl.gz` before deletion, and `load_archived_checks()` restores them for future ML training.
