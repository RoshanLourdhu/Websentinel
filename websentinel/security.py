"""URL validation, SSRF protection, DNS pinning, and safe redirect handling."""

from dataclasses import dataclass
import http.client
import ipaddress
import socket
import ssl
from urllib.parse import urljoin, urlparse, urlunparse

_BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata.goog",
        "169.254.169.254",
        "100.100.100.200",
        "fd00:ec2::254",
    }
)

_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal")


class UnsafeTargetError(ValueError):
    """Raised when a URL or resolved network destination violates SSRF/security policy."""


@dataclass(frozen=True)
class ValidatedTarget:
    """Normalized, SSRF-validated target destination."""

    url: str
    scheme: str
    hostname: str
    port: int
    resolved_ips: tuple[str, ...]


def validate_ip_address(ip_str: str, allow_private: bool = False) -> str:
    """Validate an IP address string and reject loopback, private, link-local, or reserved ranges."""
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError as exc:
        raise UnsafeTargetError(f"Invalid IP address: {ip_str}") from exc

    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        validate_ip_address(str(ip.ipv4_mapped), allow_private=allow_private)

    if not allow_private:
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
            or not ip.is_global
        ):
            raise UnsafeTargetError(f"Blocked non-public IP address: {ip_str}")

    return str(ip)


def resolve_and_validate_host(
    hostname: str,
    port: int,
    allow_private: bool = False,
) -> tuple[str, ...]:
    """Resolve hostname via DNS and validate every returned IP against SSRF policy."""
    try:
        addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeTargetError(f"DNS resolution failed for host: {hostname}") from exc

    if not addr_info:
        raise UnsafeTargetError(f"No DNS records returned for host: {hostname}")

    validated: list[str] = []
    for entry in addr_info:
        raw_ip = entry[4][0]
        # Strip IPv6 scope ID if present (e.g. fe80::1%eth0)
        clean_ip = raw_ip.split("%", 1)[0]
        checked = validate_ip_address(clean_ip, allow_private=allow_private)
        if checked not in validated:
            validated.append(checked)

    return tuple(validated)


import re

_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def normalize_target_url(
    raw_url: str,
    allow_private: bool = False,
    allowed_ports: tuple[int, ...] = (80, 443),
) -> tuple[str, str, str, int]:
    """Normalize and syntactically validate a user-submitted URL without guessing on malformed input."""
    if not isinstance(raw_url, str):
        raise UnsafeTargetError("URL must be a string")

    url = raw_url.strip()
    if not url or any(ch.isspace() or ord(ch) < 32 for ch in url):
        raise UnsafeTargetError("URL cannot be empty or contain spaces/control characters")

    # Reject non-http schemes like javascript:data:mailto: even without //
    if ":" in url.split("/", 1)[0] and "://" not in url:
        head = url.split(":", 1)[0].lower()
        if head.isalpha() and head not in {"http", "https"}:
            raise UnsafeTargetError(f"Unsupported URL scheme: {head}")

    candidate = url if "://" in url else f"https://{url}"
    parsed = urlparse(candidate)
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise UnsafeTargetError(f"Unsupported URL scheme: {scheme or '<none>'}")

    if parsed.username is not None or parsed.password is not None:
        raise UnsafeTargetError("Embedded credentials in URL are not permitted")

    raw_host = (parsed.hostname or "").strip().rstrip(".")
    if not raw_host:
        raise UnsafeTargetError("URL must include a valid hostname")

    try:
        hostname = raw_host.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise UnsafeTargetError(f"Invalid internationalized domain name: {raw_host}") from exc

    if not allow_private:
        if hostname in _BLOCKED_HOSTNAMES or hostname.endswith(_BLOCKED_SUFFIXES):
            raise UnsafeTargetError(f"Blocked internal/metadata hostname: {hostname}")
        try:
            ipaddress.ip_address(hostname)
        except ValueError:
            # Must be a valid multi-label domain name (e.g., example.com)
            labels = hostname.split(".")
            if len(labels) < 2 or any(not _LABEL_RE.match(lbl) for lbl in labels):
                raise UnsafeTargetError(f"Invalid hostname format: {hostname}")
        else:
            validate_ip_address(hostname, allow_private=False)

    try:
        port = parsed.port
    except ValueError as exc:
        raise UnsafeTargetError("Invalid port in URL") from exc

    if port is None:
        port = 443 if scheme == "https" else 80
    elif port not in allowed_ports:
        raise UnsafeTargetError(f"Port {port} is not in allowed ports {allowed_ports}")

    # Canonicalize netloc (omit default ports :80 / :443)
    host_netloc = f"[{hostname}]" if ":" in hostname else hostname
    if (scheme == "http" and port != 80) or (scheme == "https" and port != 443):
        netloc = f"{host_netloc}:{port}"
    else:
        netloc = host_netloc

    # Normalize root path '/' -> '' so https://example.com and https://example.com/ match
    path = parsed.path or ""
    if path == "/":
        path = ""

    canonical = urlunparse((scheme, netloc, path, parsed.params, parsed.query, ""))
    return canonical, scheme, hostname, port


def validate_target_url(
    raw_url: str,
    allow_private: bool = False,
    allowed_ports: tuple[int, ...] = (80, 443),
    resolve_dns: bool = True,
) -> ValidatedTarget:
    """Validate URL syntax, scheme, port, hostname, and resolved IP addresses."""
    canonical, scheme, hostname, port = normalize_target_url(
        raw_url,
        allow_private=allow_private,
        allowed_ports=allowed_ports,
    )

    resolved_ips: tuple[str, ...] = ()
    if resolve_dns:
        resolved_ips = resolve_and_validate_host(hostname, port, allow_private=allow_private)

    return ValidatedTarget(
        url=canonical,
        scheme=scheme,
        hostname=hostname,
        port=port,
        resolved_ips=resolved_ips,
    )


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPSConnection that dials a pre-validated IP while preserving SNI hostname."""

    def __init__(
        self,
        connect_ip: str,
        sni_host: str,
        port: int,
        timeout: int,
        context: ssl.SSLContext,
    ) -> None:
        super().__init__(connect_ip, port=port, timeout=timeout, context=context)
        self._sni_host = sni_host

    def connect(self) -> None:
        sock = socket.create_connection((self.host, self.port), self.timeout, self.source_address)
        if self._tunnel_host:
            self.sock = sock
            self._tunnel()
        self.sock = self._context.wrap_socket(sock, server_hostname=self._sni_host)


def safe_fetch(
    url: str,
    method: str = "GET",
    timeout: int = 10,
    max_redirects: int = 5,
    max_bytes: int = 1_048_576,
    allow_private: bool = False,
    allowed_ports: tuple[int, ...] = (80, 443),
    headers: dict[str, str] | None = None,
) -> dict:
    """Perform an SSRF-safe HTTP/HTTPS request with pinned-IP connect and redirect validation."""
    current_url = url
    req_headers = {"User-Agent": "WebSentinel/2.0", **(headers or {})}
    redirects = 0

    while True:
        target = validate_target_url(
            current_url,
            allow_private=allow_private,
            allowed_ports=allowed_ports,
            resolve_dns=True,
        )
        pinned_ip = target.resolved_ips[0]
        parsed = urlparse(target.url)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        host_header = target.hostname
        if (target.scheme == "http" and target.port != 80) or (
            target.scheme == "https" and target.port != 443
        ):
            host_header = f"{target.hostname}:{target.port}"

        conn: http.client.HTTPConnection
        if target.scheme == "https":
            conn = _PinnedHTTPSConnection(
                pinned_ip,
                target.hostname,
                target.port,
                timeout=timeout,
                context=ssl.create_default_context(),
            )
        else:
            conn = http.client.HTTPConnection(pinned_ip, port=target.port, timeout=timeout)

        try:
            conn.request(method, path, headers={"Host": host_header, **req_headers})
            resp = conn.getresponse()
            if resp.status in {301, 302, 303, 307, 308}:
                location = resp.getheader("Location")
                resp.read(0)
                if not location:
                    return {
                        "status_code": resp.status,
                        "final_url": target.url,
                        "resolved_ip": pinned_ip,
                        "redirects": redirects,
                        "headers": dict(resp.getheaders()),
                        "body": b"",
                    }
                redirects += 1
                if redirects > max_redirects:
                    raise UnsafeTargetError(f"Exceeded maximum redirects ({max_redirects})")
                current_url = urljoin(target.url, location)
                continue

            body = resp.read(max_bytes + 1)
            if len(body) > max_bytes:
                body = body[:max_bytes]
            return {
                "status_code": resp.status,
                "final_url": target.url,
                "resolved_ip": pinned_ip,
                "redirects": redirects,
                "headers": dict(resp.getheaders()),
                "body": body,
            }
        finally:
            conn.close()
