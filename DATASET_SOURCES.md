# WebSentinel 2.0 — Dataset Sources

1. **Primary Dataset — WebSentinel Monitoring Telemetry (`sentinel.db`):** Self-collected `checks`, `targets`, `target_assessments`, `incidents`, `alerts`. Missing timings are preserved as `NULL`, never `0`.
2. **Chrome UX Report (CrUX):** https://developer.chrome.com/docs/crux/bigquery (API lookup via `POST /api/v2/external/{id}/crux`).
3. **HTTP Archive:** https://httparchive.org/docs (optional endpoint via `POST /api/v2/external/{id}/http-archive`).
4. **RIPE Atlas:** https://atlas.ripe.net/docs/apis/rest-api-manual/introduction/ (public measurements via `POST /api/v2/external/{id}/ripe-atlas`).
5. **Tranco Top Sites:** https://tranco-list.eu/ (top 100 sample via `POST /api/v2/external/tranco/sync`).
