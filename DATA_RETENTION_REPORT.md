# WebSentinel 2.0 — Data Retention Audit Report

## 1. Retention Inspection Findings
- **Automatic Background Cleanup:** **None.** There is no cron job, Windows scheduled task, or background scheduler cleanup loop deleting any records automatically.
- **Manual Pruning Endpoint:** `POST /api/v2/dataset/prune?retention_days=90` (calls `prune_old_records()` in `websentinel/dataset.py`, minimum `7` days).
- **Safe Archival Upgrade (Implemented):** `prune_old_records()` now exports expired `checks` to `archives/checks_archive_<ts>.jsonl.gz`, verifies the archived row count, and creates a `.bak.prune.<ts>` SQLite backup before deleting rows older than `retention_days`.

## 2. Actual Retention Table

| Data Category | Storage Location | Configured Retention | Actual Cleanup Behaviour |
| :--- | :--- | :--- | :--- |
| **Monitoring checks** | `sentinel.db` (`checks`) | Manual endpoint default: `90` days (`retention_days >= 7`); **no automatic limit** | **NO AUTOMATIC RETENTION LIMIT FOUND.** Deleted only when user manually triggers `POST /api/v2/dataset/prune` (now archived to `.jsonl.gz` + backed up first). |
| **Website targets** | `sentinel.db` (`targets`) | **NO AUTOMATIC RETENTION LIMIT FOUND.** | Retained indefinitely until user explicitly deletes via `DELETE /api/v2/targets/{id}`. |
| **Incidents** | `sentinel.db` (`incidents`) | **NO AUTOMATIC RETENTION LIMIT FOUND.** | Retained indefinitely (excluded from `prune_old_records()`). |
| **Alerts** | `sentinel.db` (`alerts`) | **NO AUTOMATIC RETENTION LIMIT FOUND.** | Retained indefinitely (excluded from `prune_old_records()`). |
| **SSL history** | `checks` & `target_assessments` | `checks`: manual `90`d prune; `target_assessments`: **NO AUTOMATIC RETENTION LIMIT FOUND.** | `target_assessments` retained indefinitely; `checks` retained unless manually pruned. |
| **External observations** | `network_measurements`, `tranco_catalog` | **NO AUTOMATIC RETENTION LIMIT FOUND.** | `network_measurements` retained indefinitely; `tranco_catalog` replaced on manual Tranco sync. |
| **ML predictions** | `sentinel.db` (`model_predictions`) | Manual endpoint default: `90` days; **no automatic limit** | Deleted only when user manually triggers `POST /api/v2/dataset/prune`. |
| **ML models** | `models/` (when trained) | **NO AUTOMATIC RETENTION LIMIT FOUND.** | Versioned `.joblib` files retained indefinitely on disk. |
| **Application logs** | Console stdout/stderr (Uvicorn) | **RETENTION PERIOD NOT VERIFIED.** | No persistent file logger or log rotation configured. |
| **Backups** | `sentinel.db.bak.*` | **NO AUTOMATIC RETENTION LIMIT FOUND.** | Retained indefinitely on disk. |

## 3. Recommended Retention Policy
1. **Raw `checks`:** Retain **90 days** in SQLite (`sentinel.db`) for fast dashboard queries; archive older checks into `archives/checks_archive_<ts>.jsonl.gz` (already implemented) so ML training can load full multi-month history via `load_archived_checks()`.
2. **Aggregated Hourly/Daily Rollups (Future):** Compute hourly/daily rollups before pruning raw checks beyond 90 days.
3. **`incidents`, `alerts`, `target_assessments`:** Retain **indefinitely** (low storage footprint, high audit/MTTR/MTBF value).
4. **`model_predictions`:** Retain **30–90 days** in SQLite.
5. **Backups:** Retain the last **7 daily** or pre-migration `.bak` files.
