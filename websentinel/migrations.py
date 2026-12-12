"""Database schema initialization and v1-to-v2 migration."""

from datetime import datetime, timezone
from pathlib import Path
import shutil
import sqlite3
from urllib.parse import urlparse

from websentinel.config import DEFAULT_SITES
from websentinel.db import DbTarget, is_postgres_target
from websentinel.storage import get_connection, get_schema_version

SCHEMA_VERSION = 4

SCHEMA_SQL = """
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
    latency_warn_ms INTEGER NOT NULL DEFAULT 1000,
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
    resolved_ip TEXT,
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
    tls_issuer TEXT,
    error_type TEXT,
    error_message TEXT,
    FOREIGN KEY (target_id) REFERENCES targets(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS target_assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_id INTEGER NOT NULL,
    assessed_at TEXT NOT NULL,
    dns_a_json TEXT,
    dns_aaaa_json TEXT,
    dns_mx_json TEXT,
    dns_ns_json TEXT,
    security_headers_json TEXT,
    http_headers_json TEXT,
    security_score INTEGER,
    tls_issuer TEXT,
    tls_subject TEXT,
    tls_expires_at TEXT,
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
    status TEXT NOT NULL DEFAULT 'open',
    dedup_key TEXT,
    channel TEXT NOT NULL DEFAULT 'ui',
    message TEXT NOT NULL,
    delivery_status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    created_at TEXT NOT NULL,
    acknowledged_at TEXT,
    resolved_at TEXT,
    FOREIGN KEY (target_id) REFERENCES targets(id) ON DELETE CASCADE,
    FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS alert_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    rule_type TEXT NOT NULL UNIQUE,
    severity TEXT NOT NULL,
    threshold_value REAL,
    consecutive_count INTEGER NOT NULL DEFAULT 1,
    cooldown_sec INTEGER NOT NULL DEFAULT 900,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notification_channels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    channel_type TEXT NOT NULL,
    config_json TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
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
    payload_json TEXT,
    measured_at TEXT NOT NULL,
    FOREIGN KEY (target_id) REFERENCES targets(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS external_source_status (
    source_name TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    last_sync_at TEXT,
    last_status TEXT NOT NULL DEFAULT 'not_synced',
    imported_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    categories_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tranco_catalog (
    rank INTEGER NOT NULL,
    domain TEXT NOT NULL UNIQUE,
    imported_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_id INTEGER,
    question TEXT NOT NULL,
    mode TEXT NOT NULL,
    model_name TEXT,
    inference_ok INTEGER NOT NULL,
    latency_ms REAL,
    error_message TEXT,
    created_at TEXT NOT NULL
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
    input_features_json TEXT,
    explanation TEXT,
    predicted_at TEXT NOT NULL,
    FOREIGN KEY (target_id) REFERENCES targets(id) ON DELETE CASCADE,
    FOREIGN KEY (check_id) REFERENCES checks(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_checks_target_time ON checks(target_id, checked_at);
CREATE INDEX IF NOT EXISTS idx_checks_target_up_time ON checks(target_id, is_up, checked_at);
CREATE INDEX IF NOT EXISTS idx_checks_time ON checks(checked_at);
CREATE INDEX IF NOT EXISTS idx_assessments_target_time ON target_assessments(target_id, assessed_at);
CREATE INDEX IF NOT EXISTS idx_incidents_status_time ON incidents(status, started_at);
CREATE INDEX IF NOT EXISTS idx_incidents_target_status ON incidents(target_id, status);
CREATE INDEX IF NOT EXISTS idx_alerts_status_time ON alerts(delivery_status, created_at);
CREATE INDEX IF NOT EXISTS idx_predictions_target_model_time ON model_predictions(target_id, model_name, predicted_at);
"""


def _is_legacy_v1(conn: sqlite3.Connection) -> bool:
    """Return True if a v1 checks(site, ts, ...) table exists without target_id."""
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='checks';"
    ).fetchone()
    if not exists:
        return False
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(checks);").fetchall()}
    return "site" in cols and "target_id" not in cols


def create_backup(db_path: Path) -> Path:
    """Create a timestamped backup copy of db_path before migration."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_path = db_path.with_name(f"{db_path.name}.bak.{ts}")
    shutil.copy2(db_path, backup_path)
    return backup_path


DEFAULT_ALERT_RULES = (
    ("Website Unavailable", "outage", "critical", None, 2, 900),
    ("Repeated HTTP Failures", "repeated_http_failure", "high", None, 2, 900),
    ("Latency Threshold Exceeded", "latency_threshold", "medium", None, 1, 600),
    ("SSL Certificate Expiring Soon", "ssl_expiring", "medium", 30, 1, 86400),
    ("SSL Certificate Expired", "ssl_expired", "critical", 0, 1, 3600),
    ("Repeated DNS Failures", "repeated_dns_failure", "high", None, 2, 900),
    ("TLS Connection Failure", "tls_failure", "high", None, 1, 900),
    ("Recovery After Downtime", "recovery", "informational", None, 1, 60),
    ("Performance Degradation", "performance_degradation", "low", None, 1, 1800),
)


DEFAULT_EXTERNAL_SOURCES = (
    ("crux", ["LCP", "INP", "CLS", "FCP", "RTT", "form_factor"]),
    ("http_archive", ["page_weight", "requests", "js_bytes", "css_bytes", "image_bytes", "technologies"]),
    ("ripe_atlas", ["ping_rtt", "traceroute", "dns", "tls", "probe_country", "asn"]),
    ("tranco", ["top_domains_rank", "discovery_catalog"]),
)


def get_pg_schema_sql() -> str:
    """Return PostgreSQL-compatible DDL derived from SCHEMA_SQL plus schema_migrations."""
    pg_ddl = (
        SCHEMA_SQL
        .replace("INTEGER PRIMARY KEY AUTOINCREMENT", "INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY")
        .replace(" REAL", " DOUBLE PRECISION")
    )
    return (
        pg_ddl
        + "\nCREATE TABLE IF NOT EXISTS schema_migrations (\n"
        + "    version INTEGER PRIMARY KEY,\n"
        + "    applied_at TEXT NOT NULL\n"
        + ");\n"
    )


def _seed_external_sources(conn: object) -> None:
    import json
    for name, cats in DEFAULT_EXTERNAL_SOURCES:
        conn.execute(
            "INSERT INTO external_source_status(source_name, enabled, last_status, imported_count, categories_json) "
            "VALUES(?, 1, 'not_synced', 0, ?) ON CONFLICT DO NOTHING;",
            (name, json.dumps(cats)),
        )


def _seed_alert_rules(conn: object) -> None:
    now = datetime.now(timezone.utc).isoformat()
    for name, rtype, sev, thresh, consec, cool in DEFAULT_ALERT_RULES:
        conn.execute(
            "INSERT INTO alert_rules("
            "name, rule_type, severity, threshold_value, consecutive_count, cooldown_sec, enabled, created_at"
            ") VALUES(?, ?, ?, ?, ?, ?, 1, ?) ON CONFLICT DO NOTHING;",
            (name, rtype, sev, thresh, consec, cool, now),
        )


def _upgrade_v1_to_v2(conn: sqlite3.Connection) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(targets);").fetchall()}
    if "latency_warn_ms" not in cols:
        conn.execute("ALTER TABLE targets ADD COLUMN latency_warn_ms INTEGER NOT NULL DEFAULT 1000;")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_checks_target_up_time ON checks(target_id, is_up, checked_at);"
    )


def _upgrade_v2_to_v3(conn: sqlite3.Connection) -> None:
    alert_cols = {r["name"] for r in conn.execute("PRAGMA table_info(alerts);").fetchall()}
    for col, ddl in (
        ("status", "ALTER TABLE alerts ADD COLUMN status TEXT NOT NULL DEFAULT 'open';"),
        ("dedup_key", "ALTER TABLE alerts ADD COLUMN dedup_key TEXT;"),
        ("attempts", "ALTER TABLE alerts ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0;"),
        ("last_error", "ALTER TABLE alerts ADD COLUMN last_error TEXT;"),
        ("resolved_at", "ALTER TABLE alerts ADD COLUMN resolved_at TEXT;"),
    ):
        if col not in alert_cols:
            conn.execute(ddl)

    pred_cols = {r["name"] for r in conn.execute("PRAGMA table_info(model_predictions);").fetchall()}
    for col, ddl in (
        ("input_features_json", "ALTER TABLE model_predictions ADD COLUMN input_features_json TEXT;"),
        ("explanation", "ALTER TABLE model_predictions ADD COLUMN explanation TEXT;"),
    ):
        if col not in pred_cols:
            conn.execute(ddl)

    conn.executescript(SCHEMA_SQL)
    _seed_alert_rules(conn)


def _upgrade_v3_to_v4(conn: sqlite3.Connection) -> None:
    nm_cols = {r["name"] for r in conn.execute("PRAGMA table_info(network_measurements);").fetchall()}
    if "payload_json" not in nm_cols:
        conn.execute("ALTER TABLE network_measurements ADD COLUMN payload_json TEXT;")
    conn.executescript(SCHEMA_SQL)
    _seed_external_sources(conn)


def _seed_targets(conn: object, urls: list[str]) -> int:
    """Insert missing target URLs into targets and return count inserted."""
    now = datetime.now(timezone.utc).isoformat()
    inserted = 0
    for url in urls:
        name = urlparse(url).hostname or url
        cur = conn.execute(
            "INSERT INTO targets(name, url, created_at, updated_at) VALUES(?, ?, ?, ?) ON CONFLICT DO NOTHING;",
            (name, url, now, now),
        )
        inserted += cur.rowcount
    return inserted


def init_db(db_path: DbTarget, default_sites: tuple[str, ...] = DEFAULT_SITES) -> dict:
    """Initialize normalized schema (v4) on SQLite or PostgreSQL and migrate legacy v1 SQLite if present."""
    if is_postgres_target(db_path):
        current_version = get_schema_version(db_path)
        if current_version >= SCHEMA_VERSION:
            return {
                "schema_version": current_version,
                "migrated_from_v1": False,
                "backup_path": None,
                "migrated_rows": 0,
                "seeded_targets": 0,
            }
        with get_connection(db_path) as conn:
            conn.executescript(get_pg_schema_sql())
            seeded_targets = _seed_targets(conn, list(default_sites))
            _seed_alert_rules(conn)
            _seed_external_sources(conn)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES(?, ?) "
                "ON CONFLICT(version) DO NOTHING;",
                (SCHEMA_VERSION, datetime.now(timezone.utc).isoformat()),
            )
        return {
            "schema_version": SCHEMA_VERSION,
            "migrated_from_v1": False,
            "backup_path": None,
            "migrated_rows": 0,
            "seeded_targets": seeded_targets,
        }

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    backup_path: Path | None = None
    migrated_from_v1 = False
    migrated_rows = 0
    seeded_targets = 0

    if db_path.exists():
        with get_connection(db_path) as conn:
            version = int(conn.execute("PRAGMA user_version;").fetchone()[0])
            if version >= SCHEMA_VERSION:
                return {
                    "schema_version": version,
                    "migrated_from_v1": False,
                    "backup_path": None,
                    "migrated_rows": 0,
                    "seeded_targets": 0,
                }
            if _is_legacy_v1(conn):
                migrated_from_v1 = True

        if migrated_from_v1:
            backup_path = create_backup(db_path)

    with get_connection(db_path) as conn:
        version = int(conn.execute("PRAGMA user_version;").fetchone()[0])
        if version >= SCHEMA_VERSION:
            return {
                "schema_version": version,
                "migrated_from_v1": False,
                "backup_path": None,
                "migrated_rows": 0,
                "seeded_targets": 0,
            }

        if version == 1:
            _upgrade_v1_to_v2(conn)
            _upgrade_v2_to_v3(conn)
            _upgrade_v3_to_v4(conn)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")
            return {
                "schema_version": SCHEMA_VERSION,
                "migrated_from_v1": False,
                "backup_path": None,
                "migrated_rows": 0,
                "seeded_targets": 0,
            }

        if version == 2:
            _upgrade_v2_to_v3(conn)
            _upgrade_v3_to_v4(conn)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")
            return {
                "schema_version": SCHEMA_VERSION,
                "migrated_from_v1": False,
                "backup_path": None,
                "migrated_rows": 0,
                "seeded_targets": 0,
            }

        if version == 3:
            _upgrade_v3_to_v4(conn)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")
            return {
                "schema_version": SCHEMA_VERSION,
                "migrated_from_v1": False,
                "backup_path": None,
                "migrated_rows": 0,
                "seeded_targets": 0,
            }

        if _is_legacy_v1(conn):
            legacy_urls = [
                r[0]
                for r in conn.execute("SELECT DISTINCT site FROM checks ORDER BY site;").fetchall()
                if r[0]
            ]
            all_urls = list(dict.fromkeys([*default_sites, *legacy_urls]))
            conn.execute("ALTER TABLE checks RENAME TO checks_legacy_v1;")
            conn.executescript(SCHEMA_SQL)
            seeded_targets = _seed_targets(conn, all_urls)
            conn.execute(
                "INSERT INTO checks("
                "target_id, sweep_id, is_retry, checked_at, status_code, is_up, "
                "total_ms, tls_days_remaining, error_message"
                ") "
                "SELECT t.id, 'legacy-v1', 0, l.ts, l.code, l.ok, l.ms, l.tls_days, l.error "
                "FROM checks_legacy_v1 l "
                "JOIN targets t ON t.url = l.site "
                "ORDER BY l.id;"
            )
            legacy_count = int(conn.execute("SELECT COUNT(*) FROM checks_legacy_v1;").fetchone()[0])
            migrated_rows = int(conn.execute("SELECT COUNT(*) FROM checks;").fetchone()[0])
            if migrated_rows != legacy_count:
                raise RuntimeError(
                    f"Migration count mismatch: legacy={legacy_count}, migrated={migrated_rows}"
                )
        else:
            conn.executescript(SCHEMA_SQL)
            seeded_targets = _seed_targets(conn, list(default_sites))
        _seed_alert_rules(conn)
        _seed_external_sources(conn)

        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")

    return {
        "schema_version": SCHEMA_VERSION,
        "migrated_from_v1": migrated_from_v1,
        "backup_path": str(backup_path) if backup_path else None,
        "migrated_rows": migrated_rows,
        "seeded_targets": seeded_targets,
    }
