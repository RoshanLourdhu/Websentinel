# WebSentinel 2.0 — API Documentation

- **v1 Compatible:** `GET /`, `GET /api`, `POST /check`, `GET /report.csv`, `GET /healthz`.
- **Targets & Assessment:** `GET/POST /api/v2/targets`, `GET/PATCH/DELETE /api/v2/targets/{id}`, `POST /api/v2/targets/{id}/check`, `POST /api/v2/targets/{id}/assess`, `GET /api/v2/targets/{id}/assessment`, `GET /api/v2/targets/{id}/details`, `/performance`, `/network`, `/security`.
- **Dashboard & Reports:** `GET /api/v2/dashboard`, `GET /api/v2/dashboard/incidents`, `GET /api/v2/reports/summary`, `GET /api/v2/reports/export.csv`.
- **Incidents, Alerts & Notifications:** `GET /api/v2/incidents`, `GET/PATCH /api/v2/incidents/{id}`, `GET /api/v2/alerts`, `GET/PATCH /api/v2/alerts/{id}`, `GET/PATCH /api/v2/alert-rules`, `GET/POST /api/v2/notifications`, `POST /api/v2/notifications/test`.
- **Dataset & External Sources:** `GET /api/v2/dataset/records`, `GET /api/v2/dataset/readiness`, `POST /api/v2/dataset/prune`, `GET /api/v2/external/sources`, `PATCH /api/v2/external/sources/{name}`, `GET /api/v2/external/{id}`, `POST /api/v2/external/{id}/crux|ripe-atlas|http-archive`, `POST /api/v2/external/tranco/sync`, `GET /api/v2/external/tranco`.
- **ML & Forecasting:** `GET /api/v2/ml/status`, `POST /api/v2/ml/isolation-forest/train`, `POST /api/v2/ml/isolation-forest/predict`, `GET /api/v2/ml/predictions`, `GET /api/v2/ml/forecast/{id}`.
- **AI Assistant & Settings:** `GET /api/v2/assistant/status`, `POST /api/v2/assistant/test`, `POST /api/v2/assistant/query`, `GET/PATCH /api/v2/settings`.

Interactive Swagger UI is available at `http://127.0.0.1:8767/docs`.
