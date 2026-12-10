# WebSentinel 2.0 — Security Audit Report

- **URL & SSRF Controls (`websentinel/security.py`):**
  - Enforces `http`/`https` only; rejects embedded credentials, control characters, and non-`80`/`443` ports.
  - Blocks `localhost`, `.local`, `.internal`, cloud metadata (`169.254.169.254`, `metadata.google.internal`, `100.100.100.200`, `fd00:ec2::254`), loopback, private IPv4/IPv6, link-local, multicast, reserved, unspecified, and IPv4-mapped IPv6 addresses (both on hostname literals and post-DNS resolution).
  - Mitigates DNS rebinding via pinned-IP connections (`_open_pinned_connection` / `_PinnedHTTPSConnection`) and re-validates every `3xx` redirect destination (max 5 hops).
- **Secrets & Injection:**
  - SMTP passwords, webhook HMAC secrets, CrUX API keys, and HAR endpoints are read strictly from environment variables and masked in `/api/v2/notifications` and `/api/v2/settings`.
  - CSV exports (`/report.csv`, `/api/v2/reports/export.csv`) neutralize formula-injection prefixes (`=`, `+`, `-`, `@`, `\t`, `\r`).
  - Zero LLM-generated SQL (`websentinel/assistant.py` uses parameterized Python queries only).
- **Remaining Limitation:** Designed for `127.0.0.1` localhost single-user operation; authentication/RBAC is required before exposing on a public network.
