"""Idempotent, read-only-source migration from WebSentinel SQLite (sentinel.db) to PostgreSQL (Neon)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from websentinel.migrations import SCHEMA_VERSION, get_pg_schema_sql  # noqa: E402

# Foreign-key dependency order for all normalized v4 tables
MIGRATION_TABLES: tuple[tuple[str, str, str], ...] = (
    ("targets", "id", "id"),
    ("checks", "id", "id"),
    ("target_assessments", "id", "id"),
    ("incidents", "id", "id"),
    ("alerts", "id", "id"),
    ("alert_rules", "id", "id"),
    ("notification_channels", "id", "id"),
    ("network_measurements", "id", "id"),
    ("app_settings", "key", ""),
    ("external_source_status", "source_name", ""),
    ("tranco_catalog", "domain", ""),
    ("ai_interactions", "id", "id"),
    ("model_predictions", "id", "id"),
)

FK_INTEGRITY_CHECKS: tuple[tuple[str, str], ...] = (
    ("checks.target_id", "SELECT COUNT(*) FROM checks c LEFT JOIN targets t ON t.id = c.target_id WHERE t.id IS NULL;"),
    ("target_assessments.target_id", "SELECT COUNT(*) FROM target_assessments a LEFT JOIN targets t ON t.id = a.target_id WHERE t.id IS NULL;"),
    ("incidents.target_id", "SELECT COUNT(*) FROM incidents i LEFT JOIN targets t ON t.id = i.target_id WHERE t.id IS NULL;"),
    ("incidents.trigger_check_id", "SELECT COUNT(*) FROM incidents i LEFT JOIN checks c ON c.id = i.trigger_check_id WHERE i.trigger_check_id IS NOT NULL AND c.id IS NULL;"),
    ("alerts.target_id", "SELECT COUNT(*) FROM alerts al LEFT JOIN targets t ON t.id = al.target_id WHERE t.id IS NULL;"),
    ("alerts.incident_id", "SELECT COUNT(*) FROM alerts al LEFT JOIN incidents i ON i.id = al.incident_id WHERE al.incident_id IS NOT NULL AND i.id IS NULL;"),
    ("network_measurements.target_id", "SELECT COUNT(*) FROM network_measurements n LEFT JOIN targets t ON t.id = n.target_id WHERE t.id IS NULL;"),
    ("model_predictions.target_id", "SELECT COUNT(*) FROM model_predictions m LEFT JOIN targets t ON t.id = m.target_id WHERE t.id IS NULL;"),
    ("model_predictions.check_id", "SELECT COUNT(*) FROM model_predictions m LEFT JOIN checks c ON c.id = m.check_id WHERE m.check_id IS NOT NULL AND c.id IS NULL;"),
)


def open_sqlite_readonly(sqlite_path: Path) -> sqlite3.Connection:
    """Open SQLite database strictly in read-only URI mode so the file is never modified."""
    resolved = sqlite_path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"Source SQLite database not found: {resolved}")
    uri = f"{resolved.as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def inspect_sqlite_source(sqlite_path: Path) -> dict[str, Any]:
    """Read source SQLite schema version and table row counts without modifying the file."""
    conn = open_sqlite_readonly(sqlite_path)
    try:
        version = int(conn.execute("PRAGMA user_version;").fetchone()[0])
        existing_tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
            ).fetchall()
        }
        counts: dict[str, int] = {}
        for table_name in sorted(existing_tables):
            counts[table_name] = int(conn.execute(f'SELECT COUNT(*) FROM "{table_name}";').fetchone()[0])
        return {"schema_version": version, "counts": counts}
    finally:
        conn.close()


def migrate_sqlite_to_postgres(
    sqlite_path: Path,
    database_url: str | None = None,
    dry_run: bool = False,
    batch_size: int = 500,
) -> dict[str, Any]:
    """Migrate all v4 WebSentinel tables from read-only SQLite to PostgreSQL."""
    source_info = inspect_sqlite_source(sqlite_path)
    report: dict[str, Any] = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "source_path": str(sqlite_path.resolve()),
        "source_schema_version": source_info["schema_version"],
        "source_counts": source_info["counts"],
        "dry_run": dry_run,
        "migrated_tables": {},
        "fk_orphans": {},
        "status": "dry_run_ok" if dry_run else "pending",
    }

    if dry_run:
        return report

    if not database_url:
        raise ValueError("DATABASE_URL is required unless --dry-run is specified.")

    import psycopg

    src_conn = open_sqlite_readonly(sqlite_path)
    try:
        with psycopg.connect(database_url, autocommit=False) as pg_conn:
            for stmt in get_pg_schema_sql().split(";"):
                cleaned = stmt.strip()
                if cleaned:
                    pg_conn.execute(cleaned)

            pg_conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES(%s, %s) "
                "ON CONFLICT(version) DO NOTHING;",
                (SCHEMA_VERSION, datetime.now(timezone.utc).isoformat()),
            )

            for table_name, conflict_col, seq_col in MIGRATION_TABLES:
                if table_name not in source_info["counts"]:
                    report["migrated_tables"][table_name] = {"source": 0, "dest_before": 0, "dest": 0, "skipped": True}
                    continue

                dest_before = int(pg_conn.execute(f"SELECT COUNT(*) FROM {table_name};").fetchone()[0])
                rows = src_conn.execute(f'SELECT * FROM "{table_name}";').fetchall()
                if rows:
                    cols = list(rows[0].keys())
                    col_list = ", ".join(cols)
                    placeholders = ", ".join(["%s"] * len(cols))
                    sql = (
                        f"INSERT INTO {table_name} ({col_list}) VALUES ({placeholders}) "
                        f"ON CONFLICT ({conflict_col}) DO NOTHING;"
                    )
                    with pg_conn.cursor() as cur:
                        for i in range(0, len(rows), batch_size):
                            batch = [tuple(r[c] for c in cols) for r in rows[i : i + batch_size]]
                            cur.executemany(sql, batch)

                if seq_col:
                    pg_conn.execute(
                        f"SELECT setval(pg_get_serial_sequence('{table_name}', '{seq_col}'), "
                        f"COALESCE((SELECT MAX({seq_col}) FROM {table_name}), 1), "
                        f"(SELECT MAX({seq_col}) IS NOT NULL FROM {table_name}));"
                    )

                dest_count = int(pg_conn.execute(f"SELECT COUNT(*) FROM {table_name};").fetchone()[0])
                src_count = len(rows)
                if dest_count < src_count:
                    raise RuntimeError(
                        f"Row count mismatch on {table_name}: source={src_count}, dest={dest_count}"
                    )
                report["migrated_tables"][table_name] = {
                    "source": src_count,
                    "dest_before": dest_before,
                    "dest": dest_count,
                    "skipped": False,
                }

            for fk_name, fk_sql in FK_INTEGRITY_CHECKS:
                orphans = int(pg_conn.execute(fk_sql).fetchone()[0])
                report["fk_orphans"][fk_name] = orphans
                if orphans != 0:
                    raise RuntimeError(f"Foreign-key integrity failure on {fk_name}: {orphans} orphans")

            spot_checks: dict[str, bool] = {}
            for tbl, key_col, cmp_col in (
                ("targets", "id", "url"),
                ("checks", "id", "checked_at"),
                ("incidents", "id", "started_at"),
                ("alerts", "id", "dedup_key"),
                ("app_settings", "key", "value"),
            ):
                src_row = src_conn.execute(f'SELECT {key_col}, {cmp_col} FROM "{tbl}" ORDER BY {key_col} ASC LIMIT 1;').fetchone()
                if src_row is None:
                    spot_checks[tbl] = True
                    continue
                dest_row = pg_conn.execute(
                    f"SELECT {key_col}, {cmp_col} FROM {tbl} WHERE {key_col} = %s;",
                    (src_row[0],),
                ).fetchone()
                spot_checks[tbl] = bool(dest_row is not None and dest_row[1] == src_row[1])
            report["spot_checks"] = spot_checks

            pg_conn.commit()
            report["status"] = "success"
            report["finished_at"] = datetime.now(timezone.utc).isoformat()
            return report
    finally:
        src_conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate WebSentinel SQLite DB to PostgreSQL (Neon).")
    parser.add_argument("--sqlite-path", type=Path, default=ROOT_DIR / "sentinel.db")
    parser.add_argument("--database-url", type=str, default=os.getenv("DATABASE_URL", ""))
    parser.add_argument("--dry-run", action="store_true", help="Inspect read-only SQLite counts without connecting to Postgres.")
    parser.add_argument("--report-out", type=Path, default=None, help="Optional JSON file path for migration report.")
    args = parser.parse_args()

    result = migrate_sqlite_to_postgres(
        sqlite_path=args.sqlite_path,
        database_url=args.database_url or None,
        dry_run=args.dry_run,
    )
    rendered = json.dumps(result, indent=2)
    print(rendered)
    if args.report_out:
        args.report_out.write_text(rendered + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
