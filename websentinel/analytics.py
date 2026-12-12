"""Performance, network, security, dashboard, and report analytics."""

from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from websentinel.assessor import get_latest_assessment
from websentinel.incidents import get_incident_metrics, list_incidents
from websentinel.storage import get_connection, get_target_by_id, get_targets, row_values

RANGE_DELTAS = {
    "1h": timedelta(hours=1),
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
}


def resolve_date_range(
    range_key: str = "24h",
    start: str | None = None,
    end: str | None = None,
) -> tuple[str | None, str | None]:
    """Resolve named range or explicit ISO start/end into (start_iso, end_iso)."""
    if start or end:
        for val in (start, end):
            if val:
                datetime.fromisoformat(val.replace("Z", "+00:00"))
        return start, end
    if range_key == "all":
        return None, None
    delta = RANGE_DELTAS.get(range_key)
    if delta is None:
        raise ValueError(f"Unsupported range '{range_key}'. Use 1h, 24h, 7d, 30d, or all.")
    now = datetime.now(timezone.utc)
    return (now - delta).isoformat(), now.isoformat()


def _percentile(sorted_vals: list[float], pct: float) -> float | None:
    """Compute percentile using nearest-rank over a pre-sorted non-empty list."""
    if not sorted_vals:
        return None
    idx = max(0, min(len(sorted_vals) - 1, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 1)


def _where_time(
    target_id: int | None,
    start_iso: str | None,
    end_iso: str | None,
) -> tuple[str, list[object]]:
    clauses: list[str] = []
    params: list[object] = []
    if target_id is not None:
        clauses.append("target_id = ?")
        params.append(target_id)
    if start_iso:
        clauses.append("checked_at >= ?")
        params.append(start_iso)
    if end_iso:
        clauses.append("checked_at <= ?")
        params.append(end_iso)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where, params


def get_dashboard_overview(
    db_path: Path,
    range_key: str = "24h",
    running: bool = False,
) -> dict[str, Any]:
    """Aggregate fleet-wide dashboard KPIs, trends, status distribution, and warnings."""
    start_iso, end_iso = resolve_date_range(range_key)
    targets = get_targets(db_path)
    where_win, params_win = _where_time(None, start_iso, end_iso)

    with get_connection(db_path) as conn:
        latest_rows = {
            r["target_id"]: dict(r)
            for r in conn.execute(
                "SELECT * FROM checks WHERE id IN (SELECT MAX(id) FROM checks GROUP BY target_id);"
            ).fetchall()
        }
        win_stats = {
            r["target_id"]: dict(r)
            for r in conn.execute(
                f"SELECT target_id, COUNT(*) AS samples, "
                f"ROUND(CAST(AVG(is_up) * 100 AS NUMERIC), 2) AS uptime_pct, "
                f"ROUND(CAST(AVG(CASE WHEN is_up = 1 THEN total_ms END) AS NUMERIC), 1) AS avg_ms "
                f"FROM checks {where_win} GROUP BY target_id;",
                params_win,
            ).fetchall()
        }
        series_rows = [
            dict(r)
            for r in conn.execute(
                f"SELECT substr(checked_at, 1, 13) || ':00' AS bucket, "
                f"ROUND(CAST(AVG(is_up) * 100 AS NUMERIC), 2) AS uptime_pct, "
                f"ROUND(CAST(AVG(CASE WHEN is_up = 1 THEN total_ms END) AS NUMERIC), 1) AS avg_ms, "
                f"SUM(1 - is_up) AS failures "
                f"FROM checks {where_win} GROUP BY bucket ORDER BY bucket;",
                params_win,
            ).fetchall()
        ]
        status_dist = {
            str(r["status_code"]): r["cnt"]
            for r in conn.execute(
                f"SELECT status_code, COUNT(*) AS cnt FROM checks {where_win} GROUP BY status_code;",
                params_win,
            ).fetchall()
        }
        recent_failures = [
            dict(r)
            for r in conn.execute(
                "SELECT c.id, c.target_id, t.name AS target_name, t.url AS target_url, "
                "c.checked_at, c.status_code, c.error_type, c.error_message "
                "FROM checks c JOIN targets t ON t.id = c.target_id "
                "WHERE c.is_up = 0 ORDER BY c.id DESC LIMIT 15;"
            ).fetchall()
        ]

    inc_metrics = get_incident_metrics(db_path)

    online = 0
    offline = 0
    paused = 0
    awaiting = 0
    slow_websites: list[dict[str, Any]] = []
    ssl_warnings: list[dict[str, Any]] = []
    uptimes: list[float] = []
    latencies: list[float] = []
    targets_summary: list[dict[str, Any]] = []

    for t in targets:
        tid = t["id"]
        lat = latest_rows.get(tid)
        wst = win_stats.get(tid, {})
        if not t["enabled"]:
            paused += 1
            state = "paused"
        elif lat is None:
            awaiting += 1
            state = "pending"
        elif lat["is_up"] == 1:
            online += 1
            state = "online"
        else:
            offline += 1
            state = "offline"

        if wst.get("uptime_pct") is not None:
            uptimes.append(float(wst["uptime_pct"]))
        if wst.get("avg_ms") is not None:
            latencies.append(float(wst["avg_ms"]))

        if lat and lat["is_up"] == 1 and lat["total_ms"] is not None:
            if float(lat["total_ms"]) > float(t["latency_warn_ms"]):
                slow_websites.append(
                    {
                        "target_id": tid,
                        "name": t["name"],
                        "url": t["url"],
                        "total_ms": lat["total_ms"],
                        "latency_warn_ms": t["latency_warn_ms"],
                    }
                )

        if lat and lat["tls_days_remaining"] is not None:
            if int(lat["tls_days_remaining"]) <= int(t["tls_warn_days"]):
                ssl_warnings.append(
                    {
                        "target_id": tid,
                        "name": t["name"],
                        "url": t["url"],
                        "tls_days_remaining": lat["tls_days_remaining"],
                        "tls_warn_days": t["tls_warn_days"],
                    }
                )

        targets_summary.append(
            {
                "id": tid,
                "name": t["name"],
                "url": t["url"],
                "enabled": bool(t["enabled"]),
                "state": state,
                "uptime_pct": wst.get("uptime_pct"),
                "avg_ms": wst.get("avg_ms"),
                "samples": wst.get("samples", 0),
                "latest_status": lat["status_code"] if lat else None,
                "latest_ms": lat["total_ms"] if lat else None,
                "tls_days_remaining": lat["tls_days_remaining"] if lat else None,
                "last_checked_at": lat["checked_at"] if lat else None,
            }
        )

    return {
        "range": range_key,
        "running": running,
        "total_websites": len(targets),
        "online_websites": online,
        "offline_websites": offline,
        "paused_websites": paused,
        "awaiting_websites": awaiting,
        "average_uptime": round(sum(uptimes) / len(uptimes), 2) if uptimes else None,
        "average_response_time": round(sum(latencies) / len(latencies), 1) if latencies else None,
        "slow_websites": slow_websites,
        "active_incidents": inc_metrics["active_incidents"],
        "ssl_warnings": ssl_warnings,
        "recent_failures": recent_failures,
        "uptime_series": series_rows,
        "status_distribution": status_dist,
        "targets_summary": targets_summary,
    }


def get_target_performance(
    db_path: Path,
    target_id: int,
    range_key: str = "24h",
    start: str | None = None,
    end: str | None = None,
) -> dict[str, Any]:
    """Compute latency percentiles, uptime/failure %, status distribution, and history."""
    start_iso, end_iso = resolve_date_range(range_key, start, end)
    where, params = _where_time(target_id, start_iso, end_iso)

    with get_connection(db_path) as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                f"SELECT checked_at, status_code, is_up, dns_ms, tcp_ms, tls_ms, ttfb_ms, total_ms "
                f"FROM checks {where} ORDER BY id ASC;",
                params,
            ).fetchall()
        ]

    total = len(rows)
    successful = [r for r in rows if r["is_up"] == 1]
    failed = total - len(successful)
    valid_latencies = sorted(float(r["total_ms"]) for r in successful if r["total_ms"] is not None)

    status_dist: dict[str, int] = {}
    for r in rows:
        key = str(r["status_code"])
        status_dist[key] = status_dist.get(key, 0) + 1

    return {
        "target_id": target_id,
        "range": range_key,
        "total_checks": total,
        "successful_checks": len(successful),
        "failed_checks": failed,
        "uptime_pct": round((len(successful) / total) * 100, 2) if total > 0 else None,
        "failure_pct": round((failed / total) * 100, 2) if total > 0 else None,
        "avg_ms": round(sum(valid_latencies) / len(valid_latencies), 1) if valid_latencies else None,
        "median_ms": _percentile(valid_latencies, 50),
        "p95_ms": _percentile(valid_latencies, 95),
        "p99_ms": _percentile(valid_latencies, 99),
        "min_ms": round(valid_latencies[0], 1) if valid_latencies else None,
        "max_ms": round(valid_latencies[-1], 1) if valid_latencies else None,
        "status_distribution": status_dist,
        "history": rows[-200:],
    }


def get_target_network(
    db_path: Path,
    target_id: int,
    range_key: str = "24h",
    start: str | None = None,
    end: str | None = None,
) -> dict[str, Any]:
    """Return decomposed network timing metrics, resolved IP, redirects, and network errors."""
    start_iso, end_iso = resolve_date_range(range_key, start, end)
    where, params = _where_time(target_id, start_iso, end_iso)

    with get_connection(db_path) as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                f"SELECT checked_at, status_code, is_up, resolved_ip, dns_ms, tcp_ms, "
                f"tls_ms, ttfb_ms, total_ms, redirect_count, response_bytes, tls_protocol, "
                f"error_type, error_message "
                f"FROM checks {where} ORDER BY id DESC LIMIT 200;",
                params,
            ).fetchall()
        ]

    latest = rows[0] if rows else None

    def _avg(field: str) -> float | None:
        vals = [float(r[field]) for r in rows if r["is_up"] == 1 and r[field] is not None]
        return round(sum(vals) / len(vals), 1) if vals else None

    errors = [
        {
            "checked_at": r["checked_at"],
            "status_code": r["status_code"],
            "error_type": r["error_type"],
            "error_message": r["error_message"],
        }
        for r in rows
        if r["is_up"] == 0
    ][:50]

    return {
        "target_id": target_id,
        "range": range_key,
        "latest": latest,
        "averages": {
            "dns_ms": _avg("dns_ms"),
            "tcp_ms": _avg("tcp_ms"),
            "tls_ms": _avg("tls_ms"),
            "ttfb_ms": _avg("ttfb_ms"),
            "total_ms": _avg("total_ms"),
        },
        "network_error_history": errors,
        "history": list(reversed(rows)),
    }


def get_target_security(db_path: Path, target_id: int) -> dict[str, Any] | None:
    """Return SSL certificate posture and observed security headers for a target."""
    target = get_target_by_id(db_path, target_id)
    if not target:
        return None

    with get_connection(db_path) as conn:
        latest = conn.execute(
            "SELECT * FROM checks WHERE target_id = ? ORDER BY id DESC LIMIT 1;",
            (target_id,),
        ).fetchone()
    latest_dict = dict(latest) if latest else {}
    assessment = get_latest_assessment(db_path, target_id)

    scheme = urlparse(target["url"]).scheme.lower()
    days_remaining = latest_dict.get("tls_days_remaining")
    if days_remaining is None and assessment:
        days_remaining = assessment["ssl"].get("days_remaining")

    tls_issuer = latest_dict.get("tls_issuer") or (
        assessment["ssl"].get("issuer") if assessment else None
    )
    tls_expires_at = assessment["ssl"].get("expires_at") if assessment else None

    warnings: list[str] = []
    if scheme != "https":
        warnings.append("Target uses unencrypted HTTP rather than HTTPS.")
    if days_remaining is not None and int(days_remaining) <= int(target["tls_warn_days"]):
        warnings.append(
            f"SSL certificate expires in {days_remaining} days (threshold: {target['tls_warn_days']} days)."
        )

    sec_info = assessment["security"] if assessment else {"security_score": None, "headers": {}, "observations": []}
    for obs in sec_info.get("observations", []):
        if obs["status"] == "missing":
            warnings.append(obs["note"])

    return {
        "target_id": target_id,
        "url": target["url"],
        "https_available": scheme == "https" and bool(latest_dict.get("tls_protocol") or days_remaining is not None),
        "ssl_issuer": tls_issuer,
        "ssl_expires_at": tls_expires_at,
        "days_remaining": days_remaining,
        "certificate_valid": bool(days_remaining is not None and int(days_remaining) > 0),
        "tls_protocol": latest_dict.get("tls_protocol"),
        "tls_cipher": latest_dict.get("tls_cipher"),
        "tls_warn_days": target["tls_warn_days"],
        "expiring_soon": bool(days_remaining is not None and int(days_remaining) <= int(target["tls_warn_days"])),
        "observed_security_headers": sec_info.get("headers", {}),
        "security_score": sec_info.get("security_score"),
        "configuration_warnings": warnings,
    }


def get_target_details(
    db_path: Path,
    target_id: int,
    range_key: str = "24h",
) -> dict[str, Any] | None:
    """Consolidated target intelligence view."""
    target = get_target_by_id(db_path, target_id)
    if not target:
        return None

    perf = get_target_performance(db_path, target_id, range_key=range_key)
    net = get_target_network(db_path, target_id, range_key=range_key)
    sec = get_target_security(db_path, target_id)
    assessment = get_latest_assessment(db_path, target_id)
    incidents = list_incidents(db_path, status="all", target_id=target_id, limit=25)
    inc_metrics = get_incident_metrics(db_path, target_id=target_id)

    latest_check = net["latest"]
    if not target["enabled"]:
        status = "paused"
    elif latest_check is None:
        status = "pending"
    elif latest_check["is_up"] == 1:
        status = "online"
    else:
        status = "offline"

    return {
        "target": target,
        "status": status,
        "latest_check": latest_check,
        "performance": perf,
        "network": net,
        "security": sec,
        "incidents": incidents,
        "incident_metrics": inc_metrics,
        "recent_assessment": assessment,
    }


def get_reports_summary(
    db_path: Path,
    target_id: int | None = None,
    start: str | None = None,
    end: str | None = None,
) -> list[dict[str, Any]]:
    """Build per-target SLA summary rows for the Reports page."""
    targets = [get_target_by_id(db_path, target_id)] if target_id else get_targets(db_path)
    summary: list[dict[str, Any]] = []
    for t in targets:
        if not t:
            continue
        perf = get_target_performance(db_path, t["id"], range_key="all", start=start, end=end)
        inc = get_incident_metrics(db_path, target_id=t["id"])
        summary.append(
            {
                "target_id": t["id"],
                "name": t["name"],
                "url": t["url"],
                "total_checks": perf["total_checks"],
                "uptime_pct": perf["uptime_pct"],
                "avg_ms": perf["avg_ms"],
                "p95_ms": perf["p95_ms"],
                "incidents_count": inc["total_incidents"],
                "mttr_sec": inc["mttr_sec"],
            }
        )
    return summary


def get_filtered_csv_rows(
    db_path: Path,
    target_id: int | None = None,
    start: str | None = None,
    end: str | None = None,
) -> list[tuple]:
    """Return filtered raw check rows for /api/v2/reports/export.csv."""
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
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT t.url, c.checked_at, c.status_code, c.dns_ms, c.tcp_ms, c.tls_ms, "
            f"c.ttfb_ms, c.total_ms, c.is_up, c.resolved_ip, c.redirect_count, "
            f"c.response_bytes, COALESCE(c.error_type, ''), COALESCE(c.error_message, ''), "
            f"c.tls_days_remaining, COALESCE(c.tls_protocol, ''), COALESCE(c.tls_issuer, '') "
            f"FROM checks c JOIN targets t ON t.id = c.target_id {where} ORDER BY c.id;",
            params,
        ).fetchall()
        return [row_values(r) for r in rows]
