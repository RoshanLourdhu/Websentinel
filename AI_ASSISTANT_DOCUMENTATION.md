# WebSentinel 2.0 — Local AI Assistant Documentation

## 1. Architecture
`User Question -> websentinel/assistant.py -> Controlled Read-Only Queries -> Grounded Telemetry Context -> Optional Local Ollama LLM -> Response`

- **Safety:** Never executes LLM-generated SQL or arbitrary queries. All context is gathered from validated Python query functions (`get_dashboard_overview`, `list_incidents`, `list_alerts`, `get_dataset_quality_and_readiness`, `get_recent_predictions`, `get_target_details`).
- **Optional Ollama:** Connects to `WEBSENTINEL_OLLAMA_URL` (default `http://127.0.0.1:11434`, model `WEBSENTINEL_OLLAMA_MODEL` default `llama3.2`).
- **Graceful Fallback:** When Ollama is unavailable, `/api/v2/assistant/query` returns `mode: "deterministic_fallback"` with `observed_facts`, `recommended_steps`, and `supporting_context` directly from SQLite.

## 2. Endpoints
- `GET /api/v2/assistant/status` — Reports Ollama connectivity and available models.
- `POST /api/v2/assistant/query` — Accepts `{"question": "...", "target_id": null}` (1–1000 chars).
