"""SSRF-safe decomposed HTTP/HTTPS/DNS/TCP/TLS probing engine."""

from datetime import datetime, timezone
import http.client
import socket
import ssl
import time
from typing import Any
from urllib.parse import urljoin, urlparse

from websentinel.security import UnsafeTargetError, validate_target_url


class RedirectLimitError(Exception):
    """Raised when an HTTP target exceeds the maximum allowed redirect hops."""


def _format_issuer(cert: dict[str, Any] | None) -> str | None:
    """Extract a readable issuer string from an X.509 certificate dict."""
    if not cert:
        return None
    issuer = cert.get("issuer")
    if not issuer:
        return None
    parts: dict[str, str] = {}
    for rdn in issuer:
        for key, value in rdn:
            parts[key] = value
    return parts.get("commonName") or parts.get("organizationName") or str(parts)


def _extract_tls_info(sock: ssl.SSLSocket) -> dict[str, Any]:
    """Extract TLS protocol, cipher, issuer, validity, and days remaining."""
    cert = sock.getpeercert()
    protocol = sock.version()
    cipher_info = sock.cipher()
    cipher = cipher_info[0] if cipher_info else None
    issuer = _format_issuer(cert)
    not_after = cert.get("notAfter") if cert else None
    days_remaining = None
    expires_at = None
    if not_after:
        try:
            expiry_ts = ssl.cert_time_to_seconds(not_after)
            days_remaining = int((expiry_ts - time.time()) / 86400)
            expires_at = datetime.fromtimestamp(expiry_ts, tz=timezone.utc).isoformat()
        except Exception:
            pass
    return {
        "tls_protocol": protocol,
        "tls_cipher": cipher,
        "tls_issuer": issuer,
        "tls_days_remaining": days_remaining,
        "tls_expires_at": expires_at,
    }


def _open_pinned_connection(
    pinned_ip: str,
    hostname: str,
    port: int,
    scheme: str,
    timeout: int,
) -> tuple[http.client.HTTPConnection, float, float | None, dict[str, Any]]:
    """Establish TCP (+ optional TLS) connection to pinned_ip and measure tcp_ms & tls_ms."""
    tcp_start = time.perf_counter()
    raw_sock = socket.create_connection((pinned_ip, port), timeout=timeout)
    tcp_ms = round((time.perf_counter() - tcp_start) * 1000, 1)

    tls_ms: float | None = None
    tls_info: dict[str, Any] = {
        "tls_protocol": None,
        "tls_cipher": None,
        "tls_issuer": None,
        "tls_days_remaining": None,
        "tls_expires_at": None,
    }

    if scheme == "https":
        ctx = ssl.create_default_context()
        tls_start = time.perf_counter()
        try:
            tls_sock = ctx.wrap_socket(raw_sock, server_hostname=hostname)
        except Exception:
            raw_sock.close()
            raise
        tls_ms = round((time.perf_counter() - tls_start) * 1000, 1)
        tls_info = _extract_tls_info(tls_sock)
        conn: http.client.HTTPConnection = http.client.HTTPSConnection(
            pinned_ip, port=port, timeout=timeout, context=ctx
        )
        conn.sock = tls_sock
    else:
        conn = http.client.HTTPConnection(pinned_ip, port=port, timeout=timeout)
        conn.sock = raw_sock

    return conn, tcp_ms, tls_ms, tls_info


def _connect_validated_ips(
    resolved_ips: list[str],
    hostname: str,
    port: int,
    scheme: str,
    timeout: int,
) -> tuple[str, http.client.HTTPConnection, float, float | None, dict[str, Any]]:
    """Try SSRF-validated resolved IPs in order (handles dual-stack IPv6/IPv4 timeouts)."""
    last_exc: Exception | None = None
    for ip in resolved_ips:
        try:
            conn, tcp_ms, tls_ms, tls_info = _open_pinned_connection(
                pinned_ip=ip,
                hostname=hostname,
                port=port,
                scheme=scheme,
                timeout=timeout,
            )
            return ip, conn, tcp_ms, tls_ms, tls_info
        except (TimeoutError, socket.timeout, OSError) as exc:
            last_exc = exc
            continue
    assert last_exc is not None
    raise last_exc


def probe_target_detailed(
    target: dict,
    http_timeout: int = 10,
    tls_timeout: int = 5,
    max_redirects: int = 5,
    max_response_bytes: int = 1_048_576,
    allow_private: bool = False,
    allowed_ports: tuple[int, ...] = (80, 443),
    sweep_id: str = "",
    is_retry: int = 0,
) -> dict[str, Any]:
    """Probe a target using SSRF-safe pinned-IP sockets and return check + detail metadata."""
    site = target["url"]
    method = (target.get("method") or "GET").upper()
    timeout = int(target.get("timeout_sec") or http_timeout)
    expected_status = int(target.get("expected_status") or 200)
    expected_keyword = target.get("expected_keyword")

    overall_start = time.perf_counter()
    current_url = site
    redirects = 0
    redirect_chain: list[dict[str, Any]] = []

    dns_ms: float | None = None
    tcp_ms: float | None = None
    tls_ms: float | None = None
    ttfb_ms: float | None = None
    total_ms: float | None = None
    resolved_ip: str | None = None
    status_code = 0
    response_bytes: int | None = None
    headers_dict: dict[str, str] = {}
    tls_info: dict[str, Any] = {
        "tls_protocol": None,
        "tls_cipher": None,
        "tls_issuer": None,
        "tls_days_remaining": None,
        "tls_expires_at": None,
    }
    error_type: str | None = None
    error_message = ""
    is_up = 0

    try:
        while True:
            dns_start = time.perf_counter()
            validated = validate_target_url(
                current_url,
                allow_private=allow_private,
                allowed_ports=allowed_ports,
                resolve_dns=True,
            )
            hop_dns_ms = round((time.perf_counter() - dns_start) * 1000, 1)
            if dns_ms is None:
                dns_ms = hop_dns_ms

            pinned_ip, conn, hop_tcp_ms, hop_tls_ms, hop_tls_info = _connect_validated_ips(
                resolved_ips=validated.resolved_ips,
                hostname=validated.hostname,
                port=validated.port,
                scheme=validated.scheme,
                timeout=min(timeout, tls_timeout) if validated.scheme == "https" else timeout,
            )
            resolved_ip = pinned_ip
            if tcp_ms is None:
                tcp_ms = hop_tcp_ms
            if tls_ms is None and hop_tls_ms is not None:
                tls_ms = hop_tls_ms
                tls_info = hop_tls_info

            try:
                parsed = urlparse(validated.url)
                path = parsed.path or "/"
                if parsed.query:
                    path = f"{path}?{parsed.query}"
                host_header = validated.hostname
                if (validated.scheme == "http" and validated.port != 80) or (
                    validated.scheme == "https" and validated.port != 443
                ):
                    host_header = f"{validated.hostname}:{validated.port}"

                conn.sock.settimeout(timeout)
                req_start = time.perf_counter()
                conn.request(
                    method,
                    path,
                    headers={"Host": host_header, "User-Agent": "WebSentinel/2.0"},
                )
                resp = conn.getresponse()
                hop_ttfb = round((time.perf_counter() - req_start) * 1000, 1)
                if ttfb_ms is None:
                    ttfb_ms = hop_ttfb

                status_code = int(resp.status)
                headers_dict = {k: v for k, v in resp.getheaders()}

                if status_code in {301, 302, 303, 307, 308}:
                    location = resp.getheader("Location")
                    resp.read(0)
                    if location:
                        redirects += 1
                        if redirects > max_redirects:
                            raise RedirectLimitError(f"Exceeded maximum redirects ({max_redirects})")
                        next_url = urljoin(validated.url, location)
                        redirect_chain.append({"from": validated.url, "status": status_code, "to": next_url})
                        current_url = next_url
                        continue

                body = resp.read(max_response_bytes + 1)
                if len(body) > max_response_bytes:
                    body = body[:max_response_bytes]
                response_bytes = len(body)
                total_ms = round((time.perf_counter() - overall_start) * 1000, 1)

                if expected_status == 200:
                    status_ok = 200 <= status_code < 400
                else:
                    status_ok = status_code == expected_status

                if not status_ok:
                    error_type = f"http_{status_code // 100}xx" if status_code >= 400 else "status_mismatch"
                    error_message = f"HTTP {status_code}"
                elif expected_keyword and expected_keyword not in body.decode("utf-8", errors="replace"):
                    error_type = "keyword_mismatch"
                    error_message = f"Expected keyword not found: {expected_keyword}"
                else:
                    is_up = 1
                break
            finally:
                conn.close()

    except RedirectLimitError as exc:
        error_type = "redirect_limit_exceeded"
        error_message = str(exc)
    except UnsafeTargetError as exc:
        msg = str(exc)
        error_type = "dns_error" if "DNS resolution failed" in msg else "ssrf_blocked"
        error_message = msg
    except ssl.SSLError as exc:
        error_type = "tls_error"
        error_message = str(exc)
    except (TimeoutError, socket.timeout) as exc:
        error_type = "timeout"
        error_message = str(exc) or "Connection timed out"
    except OSError as exc:
        error_type = "tcp_error" if tcp_ms is None else "network_error"
        error_message = str(exc)
    except Exception as exc:
        error_type = "network_error"
        error_message = str(exc)

    check_row = {
        "target_id": target["id"],
        "sweep_id": sweep_id or None,
        "is_retry": is_retry,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "status_code": status_code,
        "is_up": is_up,
        "resolved_ip": resolved_ip,
        "dns_ms": dns_ms,
        "tcp_ms": tcp_ms,
        "tls_ms": tls_ms,
        "ttfb_ms": ttfb_ms,
        "total_ms": total_ms,
        "redirect_count": redirects if status_code else None,
        "response_bytes": response_bytes,
        "tls_days_remaining": tls_info["tls_days_remaining"],
        "tls_protocol": tls_info["tls_protocol"],
        "tls_cipher": tls_info["tls_cipher"],
        "tls_issuer": tls_info["tls_issuer"],
        "error_type": error_type,
        "error_message": error_message,
    }
    return {
        "check": check_row,
        "headers": headers_dict,
        "redirect_chain": redirect_chain,
        "final_url": current_url,
        "tls_expires_at": tls_info["tls_expires_at"],
    }


def probe_target(
    target: dict,
    http_timeout: int = 10,
    tls_timeout: int = 5,
    sweep_id: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    """Probe a single target and return the normalized check record dict."""
    return probe_target_detailed(
        target=target,
        http_timeout=http_timeout,
        tls_timeout=tls_timeout,
        sweep_id=sweep_id,
        **kwargs,
    )["check"]
