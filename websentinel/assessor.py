"""Initial website technical assessment engine."""

from datetime import datetime, timezone
import json
from pathlib import Path
import socket
from typing import Any
from urllib.parse import urlparse

from websentinel.config import Settings
from websentinel.prober import probe_target_detailed
from websentinel.security import UnsafeTargetError, normalize_target_url, validate_target_url
from websentinel.storage import find_existing_target_by_url, get_connection, insert_returning_id

SECURITY_HEADERS: tuple[str, ...] = (
    "Strict-Transport-Security",
    "Content-Security-Policy",
    "X-Frame-Options",
    "X-Content-Type-Options",
    "Referrer-Policy",
)


def _lookup_dns_a_aaaa(hostname: str) -> tuple[list[str], list[str]]:
    """Resolve A and AAAA records for a hostname using socket.getaddrinfo."""
    ipv4: list[str] = []
    ipv6: list[str] = []
    try:
        for family, _, _, _, sockaddr in socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM):
            ip = sockaddr[0].split("%", 1)[0]
            if family == socket.AF_INET and ip not in ipv4:
                ipv4.append(ip)
            elif family == socket.AF_INET6 and ip not in ipv6:
                ipv6.append(ip)
    except socket.gaierror:
        pass
    return ipv4, ipv6


def _lookup_dns_mx_ns(hostname: str) -> tuple[list[str], list[str]]:
    """Resolve MX and NS records using dnspython with safe timeout and fallback."""
    mx_records: list[str] = []
    ns_records: list[str] = []
    try:
        import dns.resolver

        resolver = dns.resolver.Resolver()
        resolver.lifetime = 3.0
        try:
            for rdata in resolver.resolve(hostname, "MX"):
                mx_records.append(f"{rdata.preference} {str(rdata.exchange).rstrip('.')}")
        except Exception:
            pass
        try:
            for rdata in resolver.resolve(hostname, "NS"):
                ns_records.append(str(rdata.target).rstrip("."))
        except Exception:
            pass
    except Exception:
        pass
    return mx_records, ns_records


def _analyze_security_headers(headers: dict[str, str]) -> tuple[dict[str, str | None], int, list[dict[str, str]]]:
    """Inspect observed HTTP security headers without claiming confirmed vulnerabilities."""
    lower_map = {k.lower(): v for k, v in headers.items()}
    observed: dict[str, str | None] = {}
    observations: list[dict[str, str]] = []
    present_count = 0

    for header in SECURITY_HEADERS:
        val = lower_map.get(header.lower())
        observed[header] = val
        if val is not None:
            present_count += 1
            observations.append(
                {
                    "header": header,
                    "status": "present",
                    "classification": "configuration_observation",
                    "note": f"{header} header is present.",
                }
            )
        else:
            observations.append(
                {
                    "header": header,
                    "status": "missing",
                    "classification": "potential_configuration_gap",
                    "note": (
                        f"{header} header was not observed. This is a header configuration "
                        "observation, not a confirmed vulnerability."
                    ),
                }
            )

    score = round((present_count / len(SECURITY_HEADERS)) * 100)
    return observed, score, observations


def assess_target(
    db_path: Path,
    target: dict,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Run an SSRF-safe initial technical assessment and persist it to target_assessments."""
    cfg = settings or Settings.from_env()
    parsed = urlparse(target["url"])
    hostname = (parsed.hostname or "").lower()
    protocol = parsed.scheme.lower()

    detail = probe_target_detailed(
        target=target,
        http_timeout=cfg.http_timeout_sec,
        tls_timeout=cfg.tls_timeout_sec,
        max_redirects=cfg.max_redirects,
        max_response_bytes=cfg.max_response_bytes,
        allow_private=cfg.allow_private_targets,
        allowed_ports=cfg.allowed_ports,
        sweep_id="assessment",
        is_retry=0,
    )
    check = detail["check"]
    headers = detail["headers"]
    ipv4, ipv6 = _lookup_dns_a_aaaa(hostname) if hostname else ([], [])
    mx_records, ns_records = _lookup_dns_mx_ns(hostname) if hostname else ([], [])
    sec_headers, sec_score, observations = _analyze_security_headers(headers)

    lower_headers = {k.lower(): v for k, v in headers.items()}
    assessed_at = datetime.now(timezone.utc).isoformat()

    with get_connection(db_path) as conn:
        assessment_id = insert_returning_id(
            conn,
            "INSERT INTO target_assessments("
            "target_id, assessed_at, dns_a_json, dns_aaaa_json, dns_mx_json, dns_ns_json, "
            "security_headers_json, http_headers_json, security_score, "
            "tls_issuer, tls_subject, tls_expires_at"
            ") VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
            (
                target["id"],
                assessed_at,
                json.dumps(ipv4),
                json.dumps(ipv6),
                json.dumps(mx_records),
                json.dumps(ns_records),
                json.dumps(sec_headers),
                json.dumps(headers),
                sec_score,
                check["tls_issuer"],
                hostname,
                detail["tls_expires_at"],
            ),
        )

    return {
        "id": assessment_id,
        "target_id": target["id"],
        "assessed_at": assessed_at,
        "website": {
            "url": target["url"],
            "hostname": hostname,
            "protocol": protocol,
            "resolved_ip": check["resolved_ip"],
            "available": bool(check["is_up"]),
            "status_code": check["status_code"],
            "redirect_count": check["redirect_count"],
            "redirect_chain": detail["redirect_chain"],
            "final_url": detail["final_url"],
            "error_type": check["error_type"],
            "error_message": check["error_message"],
        },
        "network": {
            "dns_a": ipv4,
            "dns_aaaa": ipv6,
            "dns_mx": mx_records,
            "dns_ns": ns_records,
            "dns_ms": check["dns_ms"],
            "tcp_ms": check["tcp_ms"],
            "tls_ms": check["tls_ms"],
            "ttfb_ms": check["ttfb_ms"],
            "total_ms": check["total_ms"],
        },
        "ssl": {
            "valid": bool(check["tls_days_remaining"] is not None and check["tls_days_remaining"] > 0),
            "issuer": check["tls_issuer"],
            "expires_at": detail["tls_expires_at"],
            "days_remaining": check["tls_days_remaining"],
            "tls_protocol": check["tls_protocol"],
            "tls_cipher": check["tls_cipher"],
        },
        "http": {
            "content_type": lower_headers.get("content-type"),
            "response_bytes": check["response_bytes"],
            "headers": headers,
        },
        "security": {
            "security_score": sec_score,
            "headers": sec_headers,
            "observations": observations,
        },
    }


def get_latest_assessment(db_path: Path, target_id: int) -> dict[str, Any] | None:
    """Return the most recent stored assessment for target_id, or None."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT a.*, t.url, t.name FROM target_assessments a "
            "JOIN targets t ON t.id = a.target_id "
            "WHERE a.target_id = ? ORDER BY a.id DESC LIMIT 1;",
            (target_id,),
        ).fetchone()
    if not row:
        return None

    r = dict(row)
    sec_headers = json.loads(r["security_headers_json"] or "{}")
    http_headers = json.loads(r["http_headers_json"] or "{}")
    dns_a = json.loads(r["dns_a_json"] or "[]")
    dns_aaaa = json.loads(r["dns_aaaa_json"] or "[]")
    dns_mx = json.loads(r["dns_mx_json"] or "[]")
    dns_ns = json.loads(r["dns_ns_json"] or "[]")
    _, _, observations = _analyze_security_headers(http_headers)

    days_remaining = None
    if r["tls_expires_at"]:
        try:
            exp_dt = datetime.fromisoformat(r["tls_expires_at"])
            days_remaining = int((exp_dt - datetime.now(timezone.utc)).total_seconds() / 86400)
        except ValueError:
            pass

    return {
        "id": r["id"],
        "target_id": r["target_id"],
        "assessed_at": r["assessed_at"],
        "website": {
            "url": r["url"],
            "name": r["name"],
            "hostname": urlparse(r["url"]).hostname,
            "protocol": urlparse(r["url"]).scheme,
        },
        "network": {
            "dns_a": dns_a,
            "dns_aaaa": dns_aaaa,
            "dns_mx": dns_mx,
            "dns_ns": dns_ns,
        },
        "ssl": {
            "issuer": r["tls_issuer"],
            "subject": r["tls_subject"],
            "expires_at": r["tls_expires_at"],
            "days_remaining": days_remaining,
        },
        "http": {
            "headers": http_headers,
        },
        "security": {
            "security_score": r["security_score"],
            "headers": sec_headers,
            "observations": observations,
        },
    }


def verify_candidate_url(
    db_path: Path,
    raw_url: str,
    settings: Settings | None = None,
    check_reachability: bool = True,
) -> dict[str, Any]:
    """Run 5-step syntax, SSRF, duplicate, DNS, and safe connectivity verification for a candidate URL."""
    cfg = settings or Settings.from_env()
    result: dict[str, Any] = {
        "raw_url": raw_url,
        "normalized_url": None,
        "valid_syntax": False,
        "ssrf_safe": False,
        "duplicate": False,
        "existing_target": None,
        "dns_resolved": False,
        "resolved_ips": [],
        "reachable": False,
        "http_status": None,
        "redirect_count": None,
        "tls_valid": None,
        "status_category": "invalid_syntax",
        "can_save": False,
        "message": "",
    }

    # Step 1 & 2: Syntax, normalization, scheme/port/private-hostname checks
    try:
        normalized, _, _, _ = normalize_target_url(
            raw_url,
            allow_private=cfg.allow_private_targets,
            allowed_ports=cfg.allowed_ports,
        )
    except UnsafeTargetError as exc:
        msg = str(exc)
        is_ssrf = "Blocked" in msg or "Port" in msg or "Unsupported" in msg or "credentials" in msg
        result["valid_syntax"] = is_ssrf
        result["status_category"] = "ssrf_blocked" if is_ssrf else "invalid_syntax"
        result["message"] = msg
        return result

    result["normalized_url"] = normalized
    result["valid_syntax"] = True
    result["ssrf_safe"] = True

    # Step 3: Duplicate detection
    existing = find_existing_target_by_url(db_path, normalized)
    if existing:
        result["duplicate"] = True
        result["existing_target"] = {
            "id": existing["id"],
            "name": existing["name"],
            "url": existing["url"],
            "monitoring_status": existing["monitoring_status"],
        }
        result["status_category"] = "already_exists"
        result["message"] = (
            f"Website already exists: {existing['url']} "
            f"(current status: {existing['monitoring_status']})."
        )
        return result

    # Step 4: DNS resolution & IP SSRF validation
    try:
        validated = validate_target_url(
            normalized,
            allow_private=cfg.allow_private_targets,
            allowed_ports=cfg.allowed_ports,
            resolve_dns=True,
        )
    except UnsafeTargetError as exc:
        msg = str(exc)
        if "DNS resolution failed" in msg or "No DNS records" in msg:
            result["status_category"] = "dns_unresolvable"
            result["message"] = f"Domain does not resolve via DNS ({msg})."
        else:
            result["ssrf_safe"] = False
            result["status_category"] = "ssrf_blocked"
            result["message"] = msg
        return result

    result["dns_resolved"] = True
    result["resolved_ips"] = list(validated.resolved_ips)

    if not check_reachability:
        result["status_category"] = "valid_reachable"
        result["can_save"] = True
        result["message"] = f"URL syntax and DNS verified ({validated.resolved_ips[0]})."
        return result

    # Step 5: Safe connectivity probe
    detail = probe_target_detailed(
        target={"id": 0, "url": normalized, "method": "GET", "timeout_sec": min(cfg.http_timeout_sec, 6)},
        http_timeout=min(cfg.http_timeout_sec, 6),
        tls_timeout=cfg.tls_timeout_sec,
        max_redirects=cfg.max_redirects,
        max_response_bytes=cfg.max_response_bytes,
        allow_private=cfg.allow_private_targets,
        allowed_ports=cfg.allowed_ports,
        sweep_id="verify",
    )
    chk = detail["check"]
    code = int(chk["status_code"] or 0)
    err_type = chk.get("error_type")
    result["http_status"] = code if code > 0 else None
    result["redirect_count"] = chk.get("redirect_count")
    if chk.get("tls_days_remaining") is not None:
        result["tls_valid"] = chk["tls_days_remaining"] > 0

    if chk["is_up"] == 1:
        result["reachable"] = True
        result["can_save"] = True
        if (chk.get("redirect_count") or 0) > 0:
            result["status_category"] = "redirected"
            result["message"] = f"Reachable via {chk['redirect_count']} redirect(s) (HTTP {code}, {chk['total_ms']} ms)."
        else:
            result["status_category"] = "valid_reachable"
            result["message"] = f"Website verified and reachable (HTTP {code}, {chk['total_ms']} ms)."
    elif code >= 400:
        # 403, 404, 405, 429, 5xx are valid reachable websites, NOT nonexistent domains
        result["reachable"] = True
        result["can_save"] = True
        result["status_category"] = "http_error_reachable"
        note = " (site may rate-limit or block automated bots)" if code in (403, 405, 429) else ""
        result["message"] = f"Domain resolved and responded with HTTP {code}{note}."
    elif err_type == "tls_error":
        result["can_save"] = True
        result["tls_valid"] = False
        result["status_category"] = "tls_error"
        result["message"] = f"DNS resolved, but TLS handshake failed: {chk.get('error_message')}"
    elif err_type == "ssrf_blocked":
        result["ssrf_safe"] = False
        result["can_save"] = False
        result["status_category"] = "ssrf_blocked"
        result["message"] = chk.get("error_message") or "Redirect destination blocked by SSRF policy."
    else:
        result["can_save"] = True
        result["status_category"] = "temporary_unreachable"
        result["message"] = (
            f"DNS resolved ({validated.resolved_ips[0]}), but connectivity check failed "
            f"({err_type}: {chk.get('error_message')}). You can retry or save anyway."
        )

    return result
