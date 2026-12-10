# WebSentinel 2.0 — Website Verification Report

> **Audit Date:** 2026-12-10 | **Total Registered Targets:** 18 (12 default + 6 user-added)

## Verification Results

| ID | Name | URL | Status Category | HTTP | Resolved IP (Sample) | TLS Issuer / Days | Checks (OK/Fail) |
| :-: | :--- | :--- | :--- | :-: | :--- | :--- | :-: |
| 1 | `www.python.org` | `https://www.python.org` | `VERIFIED_REACHABLE` | 200 | `2a04:4e42:fe7::223` | GlobalSign (`66d`) | 54 (53/1) |
| 2 | `www.wikipedia.org` | `https://www.wikipedia.org` | `VERIFIED_REACHABLE` | 200 | `2001:df2:e500:ed1a::1` | YE2 (`23d`) | 54 (53/1) |
| 3 | `www.mozilla.org` | `https://www.mozilla.org` | `VERIFIED_REACHABLE` | 200 | `2a04:4e42:25::787` | YR1 (`39d`) | 54 (53/1) |
| 4 | `www.iana.org` | `https://www.iana.org` | `VERIFIED_REACHABLE` | 200 | `2606:4700:83b6:...` | WE1 (`38d`) | 54 (53/1) |
| 5 | `www.w3.org` | `https://www.w3.org` | `VERIFIED_REACHABLE` | 200 | `2606:4700:83b1:...` | WE1 (`53d`) | 54 (53/1) |
| 6 | `www.nasa.gov` | `https://www.nasa.gov` | `VERIFIED_REACHABLE` | 200 | `2a04:fa87:fffd::c000:426c` | YE2 (`31d`) | 54 (53/1) |
| 7 | `www.bbc.com` | `https://www.bbc.com` | `VERIFIED_REACHABLE` | 200 | `151.101.208.81` | GlobalSign (`44d`) | 53 (52/1) |
| 8 | `www.gnu.org` | `https://www.gnu.org` | `CONNECTION_TIMEOUT` | 0 | `2001:470:142:5::116` | `None` (timed out) | 53 (3/50) |
| 9 | `www.debian.org` | `https://www.debian.org` | `VERIFIED_REACHABLE` | 200 | `2605:bc80:3010:...` | YR1 (`79d`) | 54 (53/1) |
| 10 | `www.kernel.org` | `https://www.kernel.org` | `VERIFIED_REACHABLE` | 200 | `...` | — | 54 (53/1) |
| 11 | `www.cloudflare.com` | `https://www.cloudflare.com` | `VERIFIED_REACHABLE` | 200 | `2606:4700::6810:7c60` | WE1 (`66d`) | 54 (53/1) |
| 12 | `www.openstreetmap.org` | `https://www.openstreetmap.org` | `VERIFIED_REACHABLE` | 200 | `2a04:4e42:25::311` | YR1 (`80d`) | 53 (52/1) |
| 13 | `twitter.com` | `https://twitter.com/` | `REDIRECTED` | 200 | `172.66.0.227` | YR2 (`62d`) | 37 (37/0) |
| 14 | `linkedin.com` | `https://linkedin.com/` | `VERIFIED_REACHABLE` | 200 | `2600:1901:0:d5ad::` | DigiCert (`133d`) | 37 (37/0) |
| 16 | `google.com` | `https://google.com` | `REDIRECTED` | 200 | `2001:4860:482b:7700::` | WE2 (`73d`) | 6 (6/0) |
| 17 | `cloudflare.com` | `https://cloudflare.com` | `REDIRECTED` | 200 | `2606:4700::6810:7c60` | WE1 (`53d`) | 6 (6/0) |
| 18 | `microsoft.com` | `https://microsoft.com` | `REDIRECTED` | 200 | `2600:140f:5e00:a82::356e` | Microsoft (`96d`) | 6 (5/1) |
| 19 | `instagram.com` | `https://instagram.com` | `REDIRECTED` | 200 | `2a03:2880:f335:...` | DigiCert (`7d`) | 6 (6/0) |

## Summary
- **Genuine & Verified Reachable / Redirected:** **17**
- **DNS-Verified but Temporarily Unreachable (`CONNECTION_TIMEOUT`):** **1** (`https://www.gnu.org` resolves cleanly via DNS `209.51.188.116` / `2001:470:142:5::116` but times out on IPv6 from this host — not a fake domain).
- **Nonexistent / Invalid / SSRF-Blocked:** **0**
- **Near-Duplicate Domain Pair:** `id=11` (`https://www.cloudflare.com`) and `id=17` (`https://cloudflare.com`, which redirects to `www.cloudflare.com`).
