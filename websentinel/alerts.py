"""Alerting engine, deduplication, cooldowns, and Email/Webhook notification delivery."""

from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import smtplib
import time
from typing import Any
import httpx

from websentinel.config import Settings
from websentinel.security import UnsafeTargetError, validate_target_url
from websentinel.storage import get_connection, insert_returning_id

logger = logging.getLogger(__name__)

VALID_SEVERITIES = ("critical", "high", "medium", "low", "informational")
VALID_ALERT_STATUSES = ("open", "acknowledged", "resolved")


def get_smtp_env_status() -> dict[str, Any]:
    """Return non-secret SMTP environment configuration status."""
    host = os.getenv("WEBSENTINEL_SMTP_HOST", "").strip()
    port = int(os.getenv("WEBSENTINEL_SMTP_PORT", "587") or "587")
    from_addr = os.getenv("WEBSENTINEL_SMTP_FROM", "").strip()
    to_addr = os.getenv("WEBSENTINEL_SMTP_TO", "").strip()
    user = os.getenv("WEBSENTINEL_SMTP_USER", "").strip()
    pw_set = bool(os.getenv("WEBSENTINEL_SMTP_PASSWORD", ""))
    configured = bool(host and to_addr)
    return {
        "configured": configured,
        "smtp_host": host or None,
        "smtp_port": port,
        "smtp_from": from_addr or "websentinel@localhost",
        "smtp_to": to_addr or None,
        "smtp_user": user or None,
        "smtp_password_configured": pw_set,
        "status": "configured" if configured else "not_configured",
        "note": (
            f"SMTP configured for {host}:{port} -> {to_addr}"
            if configured
            else "SMTP not configured. Set WEBSENTINEL_SMTP_HOST, WEBSENTINEL_SMTP_TO (and optional PORT/USER/PASSWORD/FROM) env vars."
        ),
    }


def send_test_email(to_email: str | None = None) -> dict[str, Any]:
    """Send a test email via SMTP and report genuine delivery success or failure."""
    cfg = {"to_email": to_email.strip()} if to_email and to_email.strip() else {}
    try:
        _send_email(
            cfg,
            "[WebSentinel] Test Email Notification",
            "This is a live SMTP delivery test from WebSentinel 2.0.",
        )
        return {"delivery_status": "sent", "attempts": 1, "last_error": None}
    except Exception as exc:
        return {"delivery_status": "failed", "attempts": 1, "last_error": str(exc)}


def list_notification_history(db_path: Path, limit: int = 50) -> list[dict[str, Any]]:
    """Return recent alert delivery records with status, attempts, and errors."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT a.id, a.target_id, t.name AS target_name, a.alert_type, a.severity, "
            "a.channel, a.message, a.delivery_status, a.attempts, a.last_error, a.created_at "
            "FROM alerts a JOIN targets t ON t.id = a.target_id "
            "ORDER BY a.id DESC LIMIT ?;",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def _mask_config(channel_type: str, config: dict[str, Any]) -> dict[str, Any]:
    """Return channel config with any secret-like fields masked."""
    masked = dict(config)
    for key in list(masked.keys()):
        if any(tok in key.lower() for tok in ("secret", "password", "token", "key")):
            masked[key] = "***" if masked[key] else ""
    if channel_type == "email":
        masked["smtp_password_configured"] = bool(os.getenv("WEBSENTINEL_SMTP_PASSWORD"))
    elif channel_type == "webhook":
        masked["webhook_secret_configured"] = bool(os.getenv("WEBSENTINEL_WEBHOOK_SECRET"))
    return masked


def list_alert_rules(db_path: Path) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM alert_rules ORDER BY id;").fetchall()]


def update_alert_rule(db_path: Path, rule_id: int, updates: dict[str, Any]) -> dict[str, Any] | None:
    allowed = {"severity", "threshold_value", "consecutive_count", "cooldown_sec", "enabled"}
    fields = {k: v for k, v in updates.items() if k in allowed}
    if "enabled" in fields:
        fields["enabled"] = 1 if fields["enabled"] else 0
    if not fields:
        with get_connection(db_path) as conn:
            r = conn.execute("SELECT * FROM alert_rules WHERE id = ?;", (rule_id,)).fetchone()
            return dict(r) if r else None
    assignments = ", ".join(f"{k} = ?" for k in fields)
    with get_connection(db_path) as conn:
        cur = conn.execute(f"UPDATE alert_rules SET {assignments} WHERE id = ?;", [*fields.values(), rule_id])
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM alert_rules WHERE id = ?;", (rule_id,)).fetchone()
        return dict(row) if row else None


def list_notification_channels(db_path: Path) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM notification_channels ORDER BY id;").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        cfg = json.loads(d.pop("config_json", "{}") or "{}")
        d["config"] = _mask_config(d["channel_type"], cfg)
        out.append(d)
    return out


def create_notification_channel(
    db_path: Path,
    name: str,
    channel_type: str,
    config: dict[str, Any],
    enabled: bool = True,
) -> dict[str, Any]:
    if channel_type not in ("email", "webhook"):
        raise ValueError("channel_type must be 'email' or 'webhook'")
    # Strip raw secrets if accidentally passed; secrets belong in env vars
    clean_cfg = {
        k: v
        for k, v in config.items()
        if not any(tok in k.lower() for tok in ("password", "secret", "token"))
    }
    if channel_type == "webhook":
        url = clean_cfg.get("url", "")
        validate_target_url(url, resolve_dns=False)
    elif channel_type == "email":
        if not clean_cfg.get("smtp_host") or not clean_cfg.get("to_email"):
            raise ValueError("Email channel requires smtp_host and to_email")

    now = datetime.now(timezone.utc).isoformat()
    with get_connection(db_path) as conn:
        channel_id = insert_returning_id(
            conn,
            "INSERT INTO notification_channels(name, channel_type, config_json, enabled, created_at, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?);",
            (name, channel_type, json.dumps(clean_cfg), 1 if enabled else 0, now, now),
        )
        row = dict(conn.execute("SELECT * FROM notification_channels WHERE id = ?;", (channel_id,)).fetchone())
    row.pop("config_json", None)
    row["config"] = _mask_config(channel_type, clean_cfg)
    return row


def _send_webhook(url: str, payload: dict[str, Any], allow_private: bool = False) -> None:
    validate_target_url(url, allow_private=allow_private, resolve_dns=True)
    body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "WebSentinel/2.0"}
    secret = os.getenv("WEBSENTINEL_WEBHOOK_SECRET", "")
    if secret:
        sig = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
        headers["X-WebSentinel-Signature"] = f"sha256={sig}"
    with httpx.Client(timeout=8.0, follow_redirects=False) as client:
        resp = client.post(url, content=body, headers=headers)
        if resp.status_code >= 400:
            raise RuntimeError(f"Webhook HTTP {resp.status_code}")


def _send_email(config: dict[str, Any], subject: str, body_text: str) -> None:
    host = config.get("smtp_host") or os.getenv("WEBSENTINEL_SMTP_HOST", "")
    port = int(config.get("smtp_port") or os.getenv("WEBSENTINEL_SMTP_PORT", "587"))
    from_addr = config.get("from_email") or os.getenv("WEBSENTINEL_SMTP_FROM", "websentinel@localhost")
    to_addr = config.get("to_email") or os.getenv("WEBSENTINEL_SMTP_TO", "")
    username = config.get("smtp_user") or os.getenv("WEBSENTINEL_SMTP_USER", "")
    password = os.getenv("WEBSENTINEL_SMTP_PASSWORD", "")
    use_tls = bool(config.get("use_tls", True))

    if not host or not to_addr:
        raise ValueError("SMTP host and recipient email are required")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg.set_content(body_text)

    with smtplib.SMTP(host, port, timeout=10) as smtp:
        if use_tls:
            smtp.starttls()
        if username and password:
            smtp.login(username, password)
        smtp.send_message(msg)


def dispatch_to_channels(
    db_path: Path,
    alert: dict[str, Any],
    settings: Settings | None = None,
    max_retries: int = 3,
) -> dict[str, Any]:
    """Deliver an alert to all enabled notification channels with retry & status tracking."""
    cfg = settings or Settings.from_env()
    with get_connection(db_path) as conn:
        channels = [
            dict(r)
            for r in conn.execute("SELECT * FROM notification_channels WHERE enabled = 1;").fetchall()
        ]

    if not channels:
        env_smtp = get_smtp_env_status()
        if not env_smtp["configured"]:
            return {"delivery_status": "ui_only", "attempts": 0, "last_error": None}
        channels = [{"name": "env-smtp", "channel_type": "email", "config_json": "{}"}]

    attempts = 0
    errors: list[str] = []
    sent_any = False

    for ch in channels:
        ch_cfg = json.loads(ch["config_json"] or "{}")
        for attempt in range(1, max_retries + 1):
            attempts += 1
            try:
                if ch["channel_type"] == "webhook":
                    _send_webhook(
                        ch_cfg["url"],
                        {
                            "alert_id": alert.get("id"),
                            "alert_type": alert["alert_type"],
                            "severity": alert["severity"],
                            "message": alert["message"],
                            "target_id": alert["target_id"],
                            "created_at": alert["created_at"],
                        },
                        allow_private=cfg.allow_private_targets,
                    )
                elif ch["channel_type"] == "email":
                    _send_email(
                        ch_cfg,
                        f"[WebSentinel {alert['severity'].upper()}] {alert['alert_type']}",
                        alert["message"],
                    )
                sent_any = True
                break
            except Exception as exc:
                errors.append(f"{ch['name']}#{attempt}: {exc}")
                if attempt < max_retries:
                    time.sleep(0.05)

    delivery_status = "sent" if sent_any and not errors else ("partial" if sent_any else "failed")
    last_error = "; ".join(errors) if errors else None

    if alert.get("id"):
        with get_connection(db_path) as conn:
            conn.execute(
                "UPDATE alerts SET delivery_status = ?, attempts = ?, last_error = ?, channel = ? WHERE id = ?;",
                (delivery_status, attempts, last_error, ",".join(c["channel_type"] for c in channels), alert["id"]),
            )

    return {"delivery_status": delivery_status, "attempts": attempts, "last_error": last_error}


def _create_alert_if_not_duplicate(
    db_path: Path,
    target_id: int,
    incident_id: int | None,
    alert_type: str,
    severity: str,
    message: str,
    cooldown_sec: int,
    settings: Settings | None = None,
) -> dict[str, Any] | None:
    """Create alert unless an active alert or recent cooldown alert exists for dedup_key."""
    dedup_key = f"{alert_type}:{target_id}"
    now = datetime.now(timezone.utc)
    cutoff_iso = (now - timedelta(seconds=cooldown_sec)).isoformat()

    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT id FROM alerts WHERE dedup_key = ? "
            "AND (status IN ('open', 'acknowledged') OR created_at >= ?) "
            "ORDER BY id DESC LIMIT 1;",
            (dedup_key, cutoff_iso),
        ).fetchone()
        if existing is not None:
            return None

        alert_id = insert_returning_id(
            conn,
            "INSERT INTO alerts("
            "target_id, incident_id, alert_type, severity, status, dedup_key, "
            "channel, message, delivery_status, created_at"
            ") VALUES(?, ?, ?, ?, 'open', ?, 'ui', ?, 'pending', ?);",
            (target_id, incident_id, alert_type, severity, dedup_key, message, now.isoformat()),
        )
        alert = dict(conn.execute("SELECT * FROM alerts WHERE id = ?;", (alert_id,)).fetchone())

    dispatch_to_channels(db_path, alert, settings=settings)
    return get_alert_by_id(db_path, alert["id"])


def evaluate_alerts_for_check(
    db_path: Path,
    target: dict,
    check_row: dict,
    incident_event: dict | None = None,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """Evaluate configured alert rules for a newly recorded check & optional incident transition."""
    tid = target["id"]
    name = target.get("name") or target["url"]
    rules = {r["rule_type"]: r for r in list_alert_rules(db_path) if r["enabled"]}
    created: list[dict[str, Any]] = []

    def _emit(rule_type: str, msg: str, inc_id: int | None = None, default_sev: str = "medium") -> None:
        rule = rules.get(rule_type)
        if not rule:
            return
        res = _create_alert_if_not_duplicate(
            db_path=db_path,
            target_id=tid,
            incident_id=inc_id,
            alert_type=rule_type,
            severity=rule["severity"] or default_sev,
            message=msg,
            cooldown_sec=int(rule["cooldown_sec"] or 900),
            settings=settings,
        )
        if res:
            created.append(res)

    if incident_event and incident_event.get("status") == "open":
        _emit("outage", f"{name} is unavailable: {incident_event.get('summary')}", inc_id=incident_event["id"])

    if incident_event and incident_event.get("status") == "resolved":
        # Auto-resolve open outage/failure alerts on recovery
        now_iso = datetime.now(timezone.utc).isoformat()
        with get_connection(db_path) as conn:
            conn.execute(
                "UPDATE alerts SET status = 'resolved', resolved_at = ? "
                "WHERE target_id = ? AND status IN ('open', 'acknowledged') "
                "AND alert_type IN ('outage', 'repeated_http_failure', 'repeated_dns_failure', 'tls_failure');",
                (now_iso, tid),
            )
        _emit("recovery", f"{name} recovered after {incident_event.get('duration_sec', 0)}s downtime.", inc_id=incident_event["id"])

    if check_row.get("is_up") == 0:
        err_type = check_row.get("error_type") or ""
        if err_type == "tls_error":
            _emit("tls_failure", f"{name} TLS handshake failed: {check_row.get('error_message')}")
        elif err_type in ("dns_error", "http_4xx", "http_5xx"):
            rule_key = "repeated_dns_failure" if err_type == "dns_error" else "repeated_http_failure"
            rule = rules.get(rule_key)
            consec = int(rule["consecutive_count"]) if rule else 2
            with get_connection(db_path) as conn:
                recent = conn.execute(
                    "SELECT error_type FROM checks WHERE target_id = ? ORDER BY id DESC LIMIT ?;",
                    (tid, consec),
                ).fetchall()
            if len(recent) >= consec and all(r["error_type"] == err_type for r in recent):
                _emit(rule_key, f"{name} hit {consec} consecutive {err_type} errors.")
    else:
        total_ms = check_row.get("total_ms")
        warn_ms = float(target.get("latency_warn_ms") or 1000)
        if total_ms is not None and float(total_ms) > warn_ms:
            _emit("latency_threshold", f"{name} latency {total_ms} ms exceeded threshold {warn_ms} ms.")
            if float(total_ms) > warn_ms * 2:
                _emit("performance_degradation", f"{name} experienced severe latency degradation ({total_ms} ms).")

    tls_days = check_row.get("tls_days_remaining")
    if tls_days is not None:
        warn_days = int(target.get("tls_warn_days") or 30)
        if int(tls_days) <= 0:
            _emit("ssl_expired", f"{name} SSL certificate expired ({tls_days} days).")
        elif int(tls_days) <= warn_days:
            _emit("ssl_expiring", f"{name} SSL certificate expires in {tls_days} days (threshold: {warn_days}d).")

    return created


def list_alerts(
    db_path: Path,
    status: str | None = None,
    severity: str | None = None,
    target_id: int | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    query = (
        "SELECT a.*, t.name AS target_name, t.url AS target_url "
        "FROM alerts a JOIN targets t ON t.id = a.target_id"
    )
    clauses: list[str] = []
    params: list[object] = []
    if status and status != "all":
        clauses.append("a.status = ?")
        params.append(status)
    if severity and severity != "all":
        clauses.append("a.severity = ?")
        params.append(severity)
    if target_id is not None:
        clauses.append("a.target_id = ?")
        params.append(target_id)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY a.id DESC LIMIT ?;"
    params.append(limit)
    with get_connection(db_path) as conn:
        return [dict(r) for r in conn.execute(query, params).fetchall()]


def get_alert_by_id(db_path: Path, alert_id: int) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT a.*, t.name AS target_name, t.url AS target_url "
            "FROM alerts a JOIN targets t ON t.id = a.target_id WHERE a.id = ?;",
            (alert_id,),
        ).fetchone()
        return dict(row) if row else None


def update_alert_status(db_path: Path, alert_id: int, new_status: str) -> dict[str, Any] | None:
    if new_status not in VALID_ALERT_STATUSES:
        raise ValueError(f"Invalid alert status: {new_status}")
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection(db_path) as conn:
        cur = conn.execute("SELECT id FROM alerts WHERE id = ?;", (alert_id,)).fetchone()
        if not cur:
            return None
        if new_status == "acknowledged":
            conn.execute(
                "UPDATE alerts SET status = 'acknowledged', acknowledged_at = ? WHERE id = ?;",
                (now_iso, alert_id),
            )
        elif new_status == "resolved":
            conn.execute(
                "UPDATE alerts SET status = 'resolved', resolved_at = ? WHERE id = ?;",
                (now_iso, alert_id),
            )
        else:
            conn.execute("UPDATE alerts SET status = 'open' WHERE id = ?;", (alert_id,))
    return get_alert_by_id(db_path, alert_id)
