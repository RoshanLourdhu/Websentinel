# WebSentinel 2.0 — Final Data Retention Report

## 1. Verified Implementation
- **Automatic Deletion:** **None.** No background job or cron deletes records automatically.
- **Manual Pruning (`POST /api/v2/dataset/prune?retention_days=90`):** Calls `prune_old_records()` in `websentinel/dataset.py`, which:
  1. Archives checks older than `retention_days` to `archives/checks_archive_<ts>.jsonl.gz`.
  2. Verifies the archived row count matches before deleting.
  3. Creates a `.bak.prune.<ts>` SQLite backup.
  4. Deletes only expired `checks` and `model_predictions` (preserving `targets`, `incidents`, `alerts`, `target_assessments`).
- **ML Archive Loading:** `load_archived_checks()` reads `archives/checks_archive_*.jsonl.gz` so archived history remains accessible for ML training.

## 2. Verification Tests
All 3 tests in `tests/test_retention_and_archival.py` passed on temporary DB copies: backup/restore integrity, archival before prune without premature deletion, archive readability, and legacy v1-to-v4 migration preservation.
