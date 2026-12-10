"""SQLite WAL connection management and repository queries."""

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Iterator, Optional
from urllib.parse import urlparse


@contextmanager
def get_connection(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with WAL mode and foreign keys enabled, then close it."""
    conn = sqlite3.connect(db_path, timeout=20.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_schema_version(db_path: Path) -> int:
    """Return SQLite PRAGMA user_version."""
    with get_connection(db_path) as conn:
        row = conn.execute("PRAGMA user_version;").fetchone()
        return int(row[0]) if row else 0


def get_targets(
    db_path: Path,
    enabled: Optional[bool] = None,
    search: Optional[str] = None,
) -> list[dict]:
    """Return configured monitoring targets ordered by id."""
    query = "SELECT * FROM targets"
    clauses: list[str] = []
    params: list[object] = []
    if enabled is not None:
        clauses.append("enabled = ?")
        params.append(1 if enabled else 0)
    if search:
        clauses.append("(LOWER(name) LIKE ? OR LOWER(url) LIKE ?)")
        pattern = f"%{search.strip().lower()}%"
        params.extend([pattern, pattern])
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY id;"
    with get_connection(db_path) as conn:
        return [dict(r) for r in conn.execute(query, params).fetchall()]


def get_target_by_id(db_path: Path, target_id: int) -> Optional[dict]:
    """Return a single target by id or None if not found."""
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM targets WHERE id = ?;", (target_id,)).fetchone()
        return dict(row) if row else None


def find_existing_target_by_url(db_path: Path, normalized_url: str) -> Optional[dict]:
    """Find an existing target matching normalized_url (including trailing-slash variants) with status."""
    from websentinel.security import UnsafeTargetError, normalize_target_url

    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM targets ORDER BY id;").fetchall()
        for r in rows:
            t = dict(r)
            try:
                existing_norm, _, _, _ = normalize_target_url(t["url"], allow_private=True)
            except UnsafeTargetError:
                existing_norm = t["url"].rstrip("/")
            if existing_norm == normalized_url:
                latest = conn.execute(
                    "SELECT is_up, status_code, checked_at FROM checks "
                    "WHERE target_id = ? ORDER BY id DESC LIMIT 1;",
                    (t["id"],),
                ).fetchone()
                t["monitoring_status"] = (
                    "paused"
                    if not t["enabled"]
                    else ("pending" if not latest else ("online" if latest["is_up"] else "offline"))
                )
                return t
    return None


def create_target(db_path: Path, data: dict) -> dict:
    """Insert a new monitoring target and return the created row."""
    now = datetime.now(timezone.utc).isoformat()
    url = data["url"]
    name = (data.get("name") or "").strip() or (urlparse(url).hostname or url)
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO targets("
            "name, url, method, interval_sec, timeout_sec, expected_status, "
            "expected_keyword, retry_count, tls_warn_days, latency_warn_ms, "
            "enabled, created_at, updated_at"
            ") VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
            (
                name,
                url,
                data.get("method", "GET"),
                int(data.get("interval_sec", 300)),
                int(data.get("timeout_sec", 10)),
                int(data.get("expected_status", 200)),
                data.get("expected_keyword"),
                int(data.get("retry_count", 1)),
                int(data.get("tls_warn_days", 30)),
                int(data.get("latency_warn_ms", 1000)),
                1 if data.get("enabled", True) else 0,
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM targets WHERE id = ?;", (cur.lastrowid,)).fetchone()
        return dict(row)


def update_target(db_path: Path, target_id: int, updates: dict) -> Optional[dict]:
    """Update allowed fields on a target and return the updated row, or None if missing."""
    allowed = {
        "name",
        "url",
        "method",
        "interval_sec",
        "timeout_sec",
        "expected_status",
        "expected_keyword",
        "retry_count",
        "tls_warn_days",
        "latency_warn_ms",
        "enabled",
    }
    fields = {k: v for k, v in updates.items() if k in allowed}
    if not fields:
        return get_target_by_id(db_path, target_id)

    if "enabled" in fields:
        fields["enabled"] = 1 if fields["enabled"] else 0
    fields["updated_at"] = datetime.now(timezone.utc).isoformat()

    assignments = ", ".join(f"{k} = ?" for k in fields)
    values = [*fields.values(), target_id]
    with get_connection(db_path) as conn:
        cur = conn.execute(f"UPDATE targets SET {assignments} WHERE id = ?;", values)
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM targets WHERE id = ?;", (target_id,)).fetchone()
        return dict(row) if row else None


def delete_target(db_path: Path, target_id: int) -> bool:
    """Delete a target by id (cascades to checks/incidents/etc.)."""
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM targets WHERE id = ?;", (target_id,))
        return cur.rowcount > 0


def insert_checks(db_path: Path, rows: list[dict]) -> list[int]:
    """Batch-insert normalized check records and return inserted check IDs."""
    if not rows:
        return []
    sql = (
        "INSERT INTO checks("
        "target_id, sweep_id, is_retry, checked_at, status_code, is_up, "
        "resolved_ip, dns_ms, tcp_ms, tls_ms, ttfb_ms, total_ms, "
        "redirect_count, response_bytes, tls_days_remaining, "
        "tls_protocol, tls_cipher, tls_issuer, error_type, error_message"
        ") VALUES("
        ":target_id, :sweep_id, :is_retry, :checked_at, :status_code, :is_up, "
        ":resolved_ip, :dns_ms, :tcp_ms, :tls_ms, :ttfb_ms, :total_ms, "
        ":redirect_count, :response_bytes, :tls_days_remaining, "
        ":tls_protocol, :tls_cipher, :tls_issuer, :error_type, :error_message"
        ");"
    )
    inserted_ids: list[int] = []
    with get_connection(db_path) as conn:
        for row in rows:
            payload = {
                "resolved_ip": None,
                "dns_ms": None,
                "tcp_ms": None,
                "tls_ms": None,
                "ttfb_ms": None,
                "total_ms": None,
                "redirect_count": None,
                "response_bytes": None,
                "tls_days_remaining": None,
                "tls_protocol": None,
                "tls_cipher": None,
                "tls_issuer": None,
                "error_type": None,
                "error_message": "",
                **row,
            }
            cur = conn.execute(sql, payload)
            inserted_ids.append(int(cur.lastrowid))
    return inserted_ids


def get_due_targets(db_path: Path, now_iso: str) -> list[dict]:
    """Return enabled targets whose last check is older than their interval_sec."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT t.* FROM targets t "
            "LEFT JOIN ("
            "  SELECT target_id, MAX(checked_at) AS last_checked "
            "  FROM checks GROUP BY target_id"
            ") c ON c.target_id = t.id "
            "WHERE t.enabled = 1 "
            "AND (c.last_checked IS NULL "
            "  OR (julianday(?) - julianday(c.last_checked)) * 86400.0 >= t.interval_sec) "
            "ORDER BY t.id;",
            (now_iso,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_snapshot(db_path: Path, running: bool = False) -> dict:
    """Build v1-compatible dashboard snapshot from normalized targets and checks."""
    with get_connection(db_path) as conn:
        target_rows = conn.execute(
            "SELECT id, url FROM targets WHERE enabled = 1 ORDER BY id;"
        ).fetchall()

        stats_rows = conn.execute(
            "SELECT target_id, COUNT(*) AS samples, "
            "ROUND(AVG(is_up) * 100, 2) AS uptime, "
            "ROUND(AVG(CASE WHEN is_up = 1 THEN total_ms END), 1) AS avg_ms, "
            "SUM(1 - is_up) AS failures "
            "FROM checks GROUP BY target_id;"
        ).fetchall()
        stats = {r["target_id"]: dict(r) for r in stats_rows}

        latest_rows = conn.execute(
            "SELECT c.id, t.url AS site, c.target_id, c.checked_at AS ts, "
            "c.status_code AS code, c.total_ms AS ms, c.is_up AS ok, "
            "c.error_message AS error, c.tls_days_remaining AS tls_days "
            "FROM checks c "
            "JOIN targets t ON t.id = c.target_id "
            "WHERE c.id IN (SELECT MAX(id) FROM checks GROUP BY target_id);"
        ).fetchall()
        latest = {r["target_id"]: dict(r) for r in latest_rows}

        sites = []
        for t in target_rows:
            tid = t["id"]
            entry: dict = {"site": t["url"]}
            if tid in stats:
                s = stats[tid]
                entry["samples"] = s["samples"]
                entry["uptime"] = s["uptime"]
                entry["avg_ms"] = s["avg_ms"]
                entry["failures"] = s["failures"]
            entry["latest"] = latest.get(tid)
            sites.append(entry)

        hours = [
            dict(r)
            for r in conn.execute(
                "SELECT substr(checked_at, 12, 2) AS hour, "
                "ROUND(AVG(CASE WHEN is_up = 1 THEN total_ms END), 1) AS latency, "
                "SUM(1 - is_up) AS failures "
                "FROM checks GROUP BY hour ORDER BY hour;"
            ).fetchall()
        ]

        incidents = [
            dict(r)
            for r in conn.execute(
                "WITH ordered AS ("
                "  SELECT c.id, t.url AS site, c.checked_at AS ts, "
                "  c.status_code AS code, c.total_ms AS ms, c.is_up AS ok, "
                "  c.error_message AS error, c.tls_days_remaining AS tls_days, "
                "  LAG(c.is_up) OVER (PARTITION BY c.target_id ORDER BY c.id) AS prev_ok "
                "  FROM checks c "
                "  JOIN targets t ON t.id = c.target_id"
                ") "
                "SELECT id, site, ts, code, ms, ok, error, tls_days "
                "FROM ordered "
                "WHERE ok = 0 AND (prev_ok IS NULL OR prev_ok = 1) "
                "ORDER BY id DESC LIMIT 100;"
            ).fetchall()
        ]

    return {"sites": sites, "hours": hours, "incidents": incidents, "running": running}


def get_csv_rows(db_path: Path) -> list[tuple]:
    """Return raw check rows formatted for v1-compatible CSV export."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT t.url, c.checked_at, c.status_code, c.total_ms, "
            "c.is_up, COALESCE(c.error_message, ''), c.tls_days_remaining "
            "FROM checks c "
            "JOIN targets t ON t.id = c.target_id "
            "ORDER BY c.id;"
        ).fetchall()
        return [tuple(r) for r in rows]
