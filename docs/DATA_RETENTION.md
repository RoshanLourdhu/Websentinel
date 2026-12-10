# Data Retention & Archival Policy

## Storage Engine

- **Primary Database**: SQLite (`sentinel.db`) with `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, and `PRAGMA foreign_keys=ON`.
- **Schema Version**: `4` (11 core tables: `targets`, `checks`, `incidents`, `alerts`, `alert_rules`, `notification_channels`, `network_measurements`, `model_predictions`, `target_assessments`, `dataset_snapshots`, `app_settings`, plus `schema_migrations`).

## Retention Behaviour

| Data Category | Storage Location | Automatic Deletion | Manual Cleanup / Archival |
|---|---|---|---|
| Monitoring checks | `sentinel.db` (`checks`) | **None** (`NO AUTOMATIC RETENTION LIMIT FOUND`) | `POST /api/v2/dataset/prune` archives rows older than `retain_days` to gzipped JSONL (`archives/`) before deletion |
| Targets, incidents, alerts | `sentinel.db` | **None** | Retained indefinitely unless target is deleted |
| Assessments & external metrics | `sentinel.db` | **None** | Retained indefinitely |
| ML models & metadata | `models/` | **None** | Overwritten/versioned on explicit retrain |
| External NAB benchmark | `data/external/nab/` | **None** | Static verified benchmark dataset |

## Protecting Historical ML Data

Because routine automatic pruning is disabled by default, WebSentinel preserves all historical telemetry needed for future time-series ML training. When `POST /api/v2/dataset/prune` is invoked manually, WebSentinel first exports pruned `checks` rows to compressed `.jsonl.gz` files in `archives/` so historical data remains recoverable.
