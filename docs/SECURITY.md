# Security & SSRF Protection

All user-submitted URLs and scheduled probes pass through `websentinel/security.py` and `websentinel/prober.py`.

## URL Validation & SSRF Controls

- **Allowed Schemes**: Only `http` and `https`.
- **Allowed Ports**: Configured via `Settings.allowed_ports` (`80`, `443` by default).
- **Embedded Credentials**: URLs containing `username:password@` are rejected.
- **Private / Reserved IP Blocking**: Blocks loopback (`127.0.0.0/8`, `::1`), RFC 1918 private ranges, link-local / cloud metadata (`169.254.169.254`), multicast, and reserved addresses when `allow_private_targets=False`.
- **DNS Pinning & Redirect Validation**: Hostnames are resolved once, validated against blocked IP ranges, and connected via pinned IPs. Every HTTP redirect hop (`max_redirects = 5`) is re-validated before following.
- **Resource Limits**: Enforces `http_timeout_sec` (default `10s`), `tls_timeout_sec` (default `5s`), `max_response_bytes` (default `1 MiB`), and bounded worker concurrency (`max_workers = 6`).
- **CSV Export Safety**: Formula injection characters (`=`, `+`, `-`, `@`) are neutralized in CSV exports.
- **Secret Hygiene**: SMTP passwords and webhook secrets are read from configuration/environment and never hardcoded or committed.
