# WebSentinel 2.0 — Alerting & Notification Guide

## 1. Supported Alert Rules (`alert_rules` table)
WebSentinel seeds 9 configurable alert rules (`enabled`, `severity`, `consecutive_count`, `cooldown_sec`):
1. `outage` (`critical`): Triggered when an incident opens.
2. `repeated_http_failure` (`high`): Triggered on consecutive `http_4xx`/`http_5xx` failures.
3. `latency_threshold` (`medium`): Triggered when `total_ms > target.latency_warn_ms`.
4. `ssl_expiring` (`medium`): Triggered when `0 < tls_days_remaining <= target.tls_warn_days`.
5. `ssl_expired` (`critical`): Triggered when `tls_days_remaining <= 0`.
6. `repeated_dns_failure` (`high`): Triggered on consecutive `dns_error` failures.
7. `tls_failure` (`high`): Triggered on `tls_error` handshake failures.
8. `recovery` (`informational`): Triggered when an active incident resolves (and auto-resolves active outage/failure alerts).
9. `performance_degradation` (`low`): Triggered on severe latency degradation (`> 2x latency_warn_ms`).

## 2. Deduplication & Cooldown
Alerts use `dedup_key = "{alert_type}:{target_id}"`. A new alert is suppressed if an `open`/`acknowledged` alert with the same `dedup_key` exists or if a previous alert was created within `cooldown_sec`.

## 3. Notification Channels & Secret Hygiene
Configure channels in **Notification Settings** or via `POST /api/v2/notifications`.
- **Webhook:** Validates URLs against SSRF policy; optional HMAC-SHA256 signature via `WEBSENTINEL_WEBHOOK_SECRET` env var (`X-WebSentinel-Signature`).
- **Email (SMTP):** Reads password strictly from `WEBSENTINEL_SMTP_PASSWORD` env var (never stored in SQLite or returned by `/api/v2/notifications`).
- Retries up to 3 times and records `delivery_status`, `attempts`, and `last_error` in `alerts`.
