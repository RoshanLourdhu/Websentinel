# WebSentinel 2.0 — External Integrations

All external integrations in `websentinel/external.py` are optional, non-blocking, and stored separately from local WebSentinel probes in `network_measurements` or `tranco_catalog`.

| Source | Purpose | Configuration | Limitation |
| :--- | :--- | :--- | :--- |
| **Chrome UX Report (CrUX)** | 28-day field Web Vitals (`LCP`, `INP`, `CLS`, `FCP`, `RTT`) | `WEBSENTINEL_CRUX_API_KEY` env var | Not live uptime; requires API key; small origins may return `404` |
| **HTTP Archive** | Crawl-based page weight, requests, tech observations | `WEBSENTINEL_HAR_ENDPOINT` env var | Historical crawl data, not live monitoring |
| **RIPE Atlas** | Public distributed ping/HTTP probe RTTs | None (public REST API) | Only queries existing public measurements; never creates paid measurements |
| **Tranco Top Sites** | Top 100 domain discovery catalog | None (public CSV ZIP) | Imported into `tranco_catalog` only; never auto-monitored |
