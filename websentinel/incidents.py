"""Incident lifecycle management and reliability metrics (MTTR / MTBF)."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from websentinel.storage import get_connection, insert_returning_id

VALID_INCIDENT_STATUSES = ("open", "acknowledged", "resolved")


def _parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def evaluate_incident_for_check(
    db_path: Path,
    target: dict,
    check_row: dict,
    check_id: int,
) -> dict[str, Any] | None:
    """Evaluate incident state transitions after a check is recorded."""
    target_id = target["id"]
    retry_count = int(target.get("retry_count") or 0)
    failure_threshold = retry_count + 1 if retry_count > 0 else 1

    with get_connection(db_path) as conn:
        active = conn.execute(
            "SELECT * FROM incidents WHERE target_id = ? AND status IN ('open', 'acknowledged') "
            "ORDER BY id DESC LIMIT 1;",
            (target_id,),
        ).fetchone()

        if check_row["is_up"] == 0:
            if active is not None:
                return None

            recent = conn.execute(
                "SELECT is_up FROM checks WHERE target_id = ? ORDER BY id DESC LIMIT ?;",
                (target_id, failure_threshold),
            ).fetchall()
            if len(recent) < failure_threshold or any(r["is_up"] != 0 for r in recent):
                return None

            reason = check_row.get("error_message") or check_row.get("error_type") or f"HTTP {check_row.get('status_code')}"
            summary = f"{target.get('name') or target['url']} unreachable: {reason}"
            inc_id = insert_returning_id(
                conn,
                "INSERT INTO incidents("
                "target_id, status, severity, started_at, trigger_check_id, summary, root_cause_hint"
                ") VALUES(?, 'open', 'critical', ?, ?, ?, ?);",
                (
                    target_id,
                    check_row["checked_at"],
                    check_id,
                    summary,
                    check_row.get("error_type"),
                ),
            )
            row = conn.execute("SELECT * FROM incidents WHERE id = ?;", (inc_id,)).fetchone()
            return dict(row) if row else None

        # Check succeeded -> resolve active incident if one exists
        if active is not None:
            resolved_at = check_row["checked_at"]
            try:
                duration_sec = max(
                    0,
                    int((_parse_iso(resolved_at) - _parse_iso(active["started_at"])).total_seconds()),
                )
            except Exception:
                duration_sec = 0

            conn.execute(
                "UPDATE incidents SET status = 'resolved', resolved_at = ?, duration_sec = ? "
                "WHERE id = ?;",
                (resolved_at, duration_sec, active["id"]),
            )
            row = conn.execute("SELECT * FROM incidents WHERE id = ?;", (active["id"],)).fetchone()
            return dict(row) if row else None

    return None


def list_incidents(
    db_path: Path,
    status: str | None = None,
    target_id: int | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """List incidents joined with target name/url."""
    query = (
        "SELECT i.*, t.name AS target_name, t.url AS target_url "
        "FROM incidents i JOIN targets t ON t.id = i.target_id"
    )
    clauses: list[str] = []
    params: list[object] = []
    if status and status != "all":
        clauses.append("i.status = ?")
        params.append(status)
    if target_id is not None:
        clauses.append("i.target_id = ?")
        params.append(target_id)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY i.id DESC LIMIT ?;"
    params.append(limit)
    with get_connection(db_path) as conn:
        return [dict(r) for r in conn.execute(query, params).fetchall()]


def get_incident_by_id(db_path: Path, incident_id: int) -> dict[str, Any] | None:
    """Return a single incident with target details."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT i.*, t.name AS target_name, t.url AS target_url "
            "FROM incidents i JOIN targets t ON t.id = i.target_id "
            "WHERE i.id = ?;",
            (incident_id,),
        ).fetchone()
        return dict(row) if row else None


def update_incident_status(
    db_path: Path,
    incident_id: int,
    new_status: str,
) -> dict[str, Any] | None:
    """Transition an incident to acknowledged or resolved."""
    if new_status not in VALID_INCIDENT_STATUSES:
        raise ValueError(f"Invalid incident status: {new_status}")

    with get_connection(db_path) as conn:
        existing = conn.execute("SELECT * FROM incidents WHERE id = ?;", (incident_id,)).fetchone()
        if not existing:
            return None

        if new_status == "resolved" and existing["status"] != "resolved":
            resolved_at = datetime.now(timezone.utc).isoformat()
            try:
                duration_sec = max(
                    0,
                    int((_parse_iso(resolved_at) - _parse_iso(existing["started_at"])).total_seconds()),
                )
            except Exception:
                duration_sec = 0
            conn.execute(
                "UPDATE incidents SET status = 'resolved', resolved_at = ?, duration_sec = ? "
                "WHERE id = ?;",
                (resolved_at, duration_sec, incident_id),
            )
        else:
            conn.execute(
                "UPDATE incidents SET status = ? WHERE id = ?;",
                (new_status, incident_id),
            )

    return get_incident_by_id(db_path, incident_id)


def get_incident_metrics(db_path: Path, target_id: int | None = None) -> dict[str, Any]:
    """Compute incident summary metrics; MTTR uses resolved only, MTBF requires >= 2 incidents."""
    where = "WHERE target_id = ?" if target_id is not None else ""
    params = (target_id,) if target_id is not None else ()

    with get_connection(db_path) as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                f"SELECT status, started_at, resolved_at, duration_sec FROM incidents {where} ORDER BY started_at;",
                params,
            ).fetchall()
        ]

    active = sum(1 for r in rows if r["status"] in ("open", "acknowledged"))
    resolved_rows = [r for r in rows if r["status"] == "resolved" and r["duration_sec"] is not None]
    resolved_count = len(resolved_rows)
    total_downtime_sec = sum(int(r["duration_sec"]) for r in resolved_rows)
    avg_duration_sec = round(total_downtime_sec / resolved_count, 1) if resolved_count > 0 else None

    mtbf_sec = None
    if len(rows) >= 2:
        try:
            span_sec = (_parse_iso(rows[-1]["started_at"]) - _parse_iso(rows[0]["started_at"])).total_seconds()
            operational_sec = max(0.0, span_sec - total_downtime_sec)
            mtbf_sec = round(operational_sec / (len(rows) - 1), 1)
        except Exception:
            mtbf_sec = None

    return {
        "active_incidents": active,
        "resolved_incidents": resolved_count,
        "total_incidents": len(rows),
        "total_downtime_sec": total_downtime_sec,
        "avg_incident_duration_sec": avg_duration_sec,
        "mttr_sec": avg_duration_sec,
        "mtbf_sec": mtbf_sec,
    }
