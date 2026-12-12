"""Dataset management, quality checks, retention, and ML readiness assessment."""

from datetime import datetime, timedelta, timezone
import gzip
import json
from pathlib import Path
import shutil
import statistics
from typing import Any

from websentinel.analytics import resolve_date_range
from websentinel.config import ROOT_DIR
from websentinel.storage import get_connection, is_postgres_target

MIN_DAYS_ISOLATION_FOREST = 7.0
MIN_SAMPLES_ISOLATION_FOREST = 200
MIN_DAYS_FORECASTING = 14.0
MIN_SAMPLES_FORECASTING = 300
MIN_INCIDENTS_RANDOM_FOREST = 20


def get_dataset_records(
    db_path: Path,
    target_id: int | None = None,
    start: str | None = None,
    end: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    """Return primary monitoring dataset rows with NULLs preserved."""
    start_iso, end_iso = resolve_date_range("all", start, end)
    clauses: list[str] = []
    params: list[object] = []
    if target_id is not None:
        clauses.append("c.target_id = ?")
        params.append(target_id)
    if start_iso:
        clauses.append("c.checked_at >= ?")
        params.append(start_iso)
    if end_iso:
        clauses.append("c.checked_at <= ?")
        params.append(end_iso)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(limit)

    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT c.id, c.target_id, t.url AS website_url, t.name AS website_name, "
            f"c.checked_at, c.status_code, c.is_up, c.dns_ms, c.tcp_ms, c.tls_ms, "
            f"c.ttfb_ms, c.total_ms, c.resolved_ip, c.response_bytes, c.redirect_count, "
            f"c.tls_days_remaining, c.error_type, i.id AS incident_id "
            f"FROM checks c "
            f"JOIN targets t ON t.id = c.target_id "
            f"LEFT JOIN incidents i ON i.trigger_check_id = c.id "
            f"{where} ORDER BY c.id DESC LIMIT ?;",
            params,
        ).fetchall()
        return [dict(r) for r in rows]


def get_dataset_quality_and_readiness(db_path: Path) -> dict[str, Any]:
    """Compute dataset quality metrics, missing-value analysis, duplicates, and ML readiness."""
    with get_connection(db_path) as conn:
        total = int(conn.execute("SELECT COUNT(*) FROM checks;").fetchone()[0])
        span = conn.execute(
            "SELECT MIN(checked_at) AS first_ts, MAX(checked_at) AS last_ts FROM checks;"
        ).fetchone()
        per_site = [
            dict(r)
            for r in conn.execute(
                "SELECT t.id AS target_id, t.name, t.url, COUNT(c.id) AS total_records, "
                "SUM(CASE WHEN c.is_up = 1 THEN 1 ELSE 0 END) AS successful_records, "
                "SUM(CASE WHEN c.is_up = 0 THEN 1 ELSE 0 END) AS failed_records "
                "FROM targets t LEFT JOIN checks c ON c.target_id = t.id "
                "GROUP BY t.id ORDER BY t.id;"
            ).fetchall()
        ]
        dup_groups = int(
            conn.execute(
                "SELECT COUNT(*) FROM ("
                "  SELECT target_id, checked_at FROM checks "
                "  GROUP BY target_id, checked_at HAVING COUNT(*) > 1"
                ");"
            ).fetchone()[0]
        )
        failed_total = int(
            conn.execute("SELECT COUNT(*) FROM checks WHERE is_up = 0;").fetchone()[0]
        )
        incident_count = int(conn.execute("SELECT COUNT(*) FROM incidents;").fetchone()[0])

        missing_counts: dict[str, int] = {}
        tracked_cols = (
            "dns_ms",
            "tcp_ms",
            "tls_ms",
            "ttfb_ms",
            "total_ms",
            "resolved_ip",
            "tls_days_remaining",
        )
        for col in tracked_cols:
            missing_counts[col] = int(
                conn.execute(f"SELECT COUNT(*) FROM checks WHERE {col} IS NULL;").fetchone()[0]
            )

        latencies = [
            float(r[0])
            for r in conn.execute(
                "SELECT total_ms FROM checks WHERE is_up = 1 AND total_ms IS NOT NULL;"
            ).fetchall()
        ]

    first_ts = span["first_ts"] if span else None
    last_ts = span["last_ts"] if span else None
    span_days = 0.0
    if first_ts and last_ts:
        try:
            dt1 = datetime.fromisoformat(first_ts.replace("Z", "+00:00"))
            dt2 = datetime.fromisoformat(last_ts.replace("Z", "+00:00"))
            span_days = round(max(0.0, (dt2 - dt1).total_seconds() / 86400.0), 2)
        except ValueError:
            span_days = 0.0

    missing_pct = {
        col: round((cnt / total) * 100.0, 2) if total > 0 else 0.0
        for col, cnt in missing_counts.items()
    }
    failure_pct = round((failed_total / total) * 100.0, 2) if total > 0 else 0.0

    warnings: list[str] = []
    if total == 0:
        warnings.append("No monitoring records collected yet.")
    if span_days < MIN_DAYS_ISOLATION_FOREST:
        warnings.append(
            f"Collection span is {span_days} days (minimum {MIN_DAYS_ISOLATION_FOREST} days recommended for ML)."
        )
    if missing_pct.get("dns_ms", 0.0) > 20.0:
        warnings.append(
            f"dns_ms is NULL in {missing_pct['dns_ms']}% of records (includes legacy v1 checks or failed probes)."
        )
    if dup_groups > 0:
        warnings.append(f"Detected {dup_groups} duplicate (target_id, checked_at) timestamp groups.")

    max_target_samples = max((int(s["total_records"] or 0) for s in per_site), default=0)
    max_success_samples = max((int(s["successful_records"] or 0) for s in per_site), default=0)

    if_ready = span_days >= MIN_DAYS_ISOLATION_FOREST and max_target_samples >= MIN_SAMPLES_ISOLATION_FOREST
    fc_ready = span_days >= MIN_DAYS_FORECASTING and max_success_samples >= MIN_SAMPLES_FORECASTING
    rf_ready = span_days >= MIN_DAYS_FORECASTING and incident_count >= MIN_INCIDENTS_RANDOM_FOREST

    summary_stats = (
        {
            "count": len(latencies),
            "mean_ms": round(statistics.mean(latencies), 2),
            "median_ms": round(statistics.median(latencies), 2),
            "std_ms": round(statistics.stdev(latencies), 2) if len(latencies) > 1 else 0.0,
            "min_ms": round(min(latencies), 2),
            "max_ms": round(max(latencies), 2),
        }
        if latencies
        else None
    )

    return {
        "total_records": total,
        "records_per_website": per_site,
        "collection_period": {"first_ts": first_ts, "last_ts": last_ts, "span_days": span_days},
        "missing_value_counts": missing_counts,
        "missing_value_percentage": missing_pct,
        "failure_percentage": failure_pct,
        "duplicate_records": dup_groups,
        "available_features": [
            "dns_ms",
            "tcp_ms",
            "tls_ms",
            "ttfb_ms",
            "total_ms",
            "response_bytes",
            "redirect_count",
            "tls_days_remaining",
            "is_up",
            "status_code",
            "checked_at",
        ],
        "data_quality_warnings": warnings,
        "summary_statistics": summary_stats,
        "model_readiness": {
            "isolation_forest": {
                "ready": if_ready,
                "status": "ready" if if_ready else "insufficient_data",
                "requirement": f">= {MIN_DAYS_ISOLATION_FOREST} days and >= {MIN_SAMPLES_ISOLATION_FOREST} samples/target",
                "current": f"{span_days} days, max {max_target_samples} samples/target",
            },
            "forecasting": {
                "ready": fc_ready,
                "status": "ready" if fc_ready else "insufficient_data",
                "requirement": f">= {MIN_DAYS_FORECASTING} days and >= {MIN_SAMPLES_FORECASTING} successful samples/target",
                "current": f"{span_days} days, max {max_success_samples} successful samples/target",
            },
            "random_forest": {
                "ready": rf_ready,
                "status": "ready" if rf_ready else "insufficient_data",
                "requirement": f">= {MIN_DAYS_FORECASTING} days and >= {MIN_INCIDENTS_RANDOM_FOREST} labeled incidents",
                "current": f"{span_days} days, {incident_count} incidents",
            },
        },
    }


def archive_checks_before_cutoff(
    db_path: Path,
    cutoff_iso: str,
    archive_dir: Path | None = None,
) -> dict[str, Any]:
    """Export checks older than cutoff_iso to gzipped JSONL and verify readable count."""
    out_dir = archive_dir or (ROOT_DIR / "archives")
    out_dir.mkdir(parents=True, exist_ok=True)

    with get_connection(db_path) as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM checks WHERE checked_at < ? ORDER BY id ASC;",
                (cutoff_iso,),
            ).fetchall()
        ]

    if not rows:
        return {"archived_count": 0, "archive_path": None}

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archive_path = out_dir / f"checks_archive_{ts}.jsonl.gz"
    with gzip.open(archive_path, "wt", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")

    # Verify archived file is readable and count matches before any deletion
    verified_rows = load_archived_checks(out_dir, files=[archive_path])
    if len(verified_rows) != len(rows):
        raise RuntimeError(
            f"Archive verification mismatch: expected {len(rows)}, read {len(verified_rows)}"
        )
    return {"archived_count": len(rows), "archive_path": str(archive_path)}


def load_archived_checks(
    archive_dir: Path | None = None,
    files: list[Path] | None = None,
) -> list[dict[str, Any]]:
    """Read archived historical check records from gzipped JSONL files for ML training."""
    target_dir = archive_dir or (ROOT_DIR / "archives")
    if files is None:
        if not target_dir.exists():
            return []
        files = sorted(target_dir.glob("checks_archive_*.jsonl.gz"))

    records: list[dict[str, Any]] = []
    for fp in files:
        with gzip.open(fp, "rt", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
    return records


def prune_old_records(
    db_path: Path,
    retention_days: int = 90,
    archive_dir: Path | None = None,
    create_backup_first: bool = True,
) -> dict[str, Any]:
    """Safely archive checks older than retention_days, back up DB, and prune expired rows."""
    if retention_days < 7:
        raise ValueError("retention_days must be at least 7")
    cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat()

    archive_info = archive_checks_before_cutoff(db_path, cutoff, archive_dir=archive_dir)
    backup_path = None
    if create_backup_first and archive_info["archived_count"] > 0 and not is_postgres_target(db_path) and Path(db_path).exists():
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        db_file = Path(db_path)
        backup = db_file.with_name(f"{db_file.name}.bak.prune.{ts}")
        shutil.copy2(db_file, backup)
        backup_path = str(backup)

    with get_connection(db_path) as conn:
        c_del = conn.execute("DELETE FROM checks WHERE checked_at < ?;", (cutoff,)).rowcount
        p_del = conn.execute("DELETE FROM model_predictions WHERE predicted_at < ?;", (cutoff,)).rowcount

    return {
        "deleted_checks": c_del,
        "deleted_predictions": p_del,
        "archived_checks": archive_info["archived_count"],
        "archive_path": archive_info["archive_path"],
        "backup_path": backup_path,
    }
