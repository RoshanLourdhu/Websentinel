# WebSentinel 2.0 — Database Architecture Report

## 1. Storage Systems Inventory

| Technology | Purpose | Actual Location / Config | Active? | Modules Using It | Stored Information | Required? |
| :--- | :--- | :--- | :---: | :--- | :--- | :---: |
| **SQLite (WAL Mode)** | Primary relational & time-series store (**sole source of truth**) | `C:\Users\ROSHAN\Downloads\Winter Break Activities\WebSentinel\sentinel.db` | **Yes** | `storage.py`, `migrations.py`, `scheduler.py`, `assessor.py`, `incidents.py`, `alerts.py`, `analytics.py`, `dataset.py`, `external.py`, `ml.py`, `assistant.py`, `server.py` | Targets, checks, assessments, incidents, alerts, rules, channels, external measurements, predictions, AI interactions, settings, Tranco catalog | **Required** |
| **SQLite Backups** | Pre-migration & pre-audit snapshots | `sentinel.db.bak.20261210T021710Z`, `sentinel.db.bak.audit.20261210T052133Z` | **Yes** | `migrations.py`, `dataset.py` | Point-in-time SQLite file copies | Optional (safety) |
| **Gzipped JSONL Archives** | Safe archival before manual pruning | `archives/checks_archive_<ts>.jsonl.gz` | Standby (0 files; created on prune) | `dataset.py` (`archive_checks_before_cutoff`, `load_archived_checks`) | Archived `checks` rows older than retention cutoff | Optional |
| **Joblib / JSON Model Store** | Serialized ML models & metadata | `models/if-<ts>.joblib`, `models/isolation_forest_latest.json` | Standby (not yet created; ML gated) | `ml.py` | Trained `IsolationForest` pipeline & holdout metrics | Optional (ML) |
| **In-Memory CSV Streams** | On-demand telemetry export | HTTP `/report.csv`, `/api/v2/reports/export.csv` | **Yes** | `server.py`, `analytics.py` | Streamed CSV responses (not stored on disk) | Required |
| **PostgreSQL / MySQL / Redis / Parquet / Dedicated Log Files** | — | None configured | **No** | None | None | Not used |

**Summary:** **SQLite (`sentinel.db`) is the sole primary database and source of truth.**

---

## 2. Complete Database Schema Audit (`schema_version = 4`)

| Table | Purpose | Records | PK | Foreign Keys | Key Indexes |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `targets` | Monitored website configurations & thresholds | 14 | `id` | — | `sqlite_autoindex_targets_1` (`url` UNIQUE) |
| `checks` | Continuous HTTP/DNS/TCP/TLS/TTFB telemetry | 632 | `id` | `target_id -> targets.id` | `idx_checks_target_time`, `idx_checks_target_up_time`, `idx_checks_time` |
| `target_assessments` | On-demand DNS (`A/AAAA/MX/NS`), TLS & header snapshots | 2 | `id` | `target_id -> targets.id` | `idx_assessments_target_time` |
| `incidents` | Outage lifecycle (`open`, `acknowledged`, `resolved`) | 2 | `id` | `target_id -> targets.id`, `trigger_check_id -> checks.id` | `idx_incidents_status_time`, `idx_incidents_target_status` |
| `alerts` | Rule-triggered alerts & delivery tracking | 17 | `id` | `target_id -> targets.id`, `incident_id -> incidents.id` | `idx_alerts_status_time` |
| `alert_rules` | Configurable alert thresholds & cooldowns | 9 | `id` | — | `sqlite_autoindex_alert_rules_1` (`rule_type` UNIQUE) |
| `notification_channels` | Email & Webhook destination configs (secrets in env) | 0 | `id` | — | — |
| `network_measurements` | External CrUX / HTTP Archive / RIPE Atlas records | 0 | `id` | `target_id -> targets.id` | — |
| `model_predictions` | ML anomaly scores, classifications & explanations | 0 | `id` | `target_id -> targets.id`, `check_id -> checks.id` | `idx_predictions_target_model_time` |
| `app_settings` | Persisted app config (e.g., `ollama_model`) | 1 | `key` | — | `sqlite_autoindex_app_settings_1` |
| `external_source_status` | Sync status & counts for CrUX/HAR/RIPE/Tranco | 4 | `source_name` | — | `sqlite_autoindex_external_source_status_1` |
| `tranco_catalog` | Top 100 Tranco domain discovery catalog | 100 | — | — | `sqlite_autoindex_tranco_catalog_1` (`domain` UNIQUE) |
| `ai_interactions` | Local AI Assistant query & inference audit log | 6 | `id` | — | — |
| `checks_legacy_v1` | Preserved pre-migration v1 safety table | 36 | `id` | — | `idx` |
| `sqlite_sequence` | SQLite autoincrement internal tracker | 7 | — | — | — |

### Where Each Information Category Is Stored
- **Website targets:** `targets`
- **Monitoring checks, DNS/TCP/TLS timing, SSL expiry/issuer/protocol:** `checks` (time-series) + `target_assessments` (deep DNS `A/AAAA/MX/NS` + HTTP/security headers)
- **Incidents & Alerts:** `incidents`, `alerts`, `alert_rules`
- **Notification channels:** `notification_channels`
- **External measurements & dataset metadata:** `network_measurements`, `external_source_status`, `tranco_catalog`
- **ML predictions & metadata:** `model_predictions` (+ `models/isolation_forest_latest.json` when trained)
- **AI assistant interactions:** `ai_interactions`
- **Application configuration:** `app_settings` (+ environment variables)
