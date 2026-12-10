# WebSentinel 2.0 — Ollama Local AI Setup & Diagnostics

## 1. Overview
WebSentinel integrates with a local **Ollama** server (`http://127.0.0.1:11434` by default) using `POST /api/chat` (`stream: false`, `keep_alive: "15m"`).

## 2. Model Discovery & Configuration
- WebSentinel queries `GET /api/tags` to discover installed models (e.g., `llama3:latest`).
- Selected model, base URL, and inference timeout (`120s` default to accommodate cold model loading) are persisted in `app_settings` via `GET/PATCH /api/v2/settings` or the **Application Settings** UI.
- WebSentinel never auto-downloads large models or attempts inference against an uninstalled model.

## 3. Separated Status Indicators
`GET /api/v2/assistant/status` reports:
- `server_reachable` (port 11434 reachable)
- `models_available` (installed models from `/api/tags`)
- `selected_model_installed`
- `last_inference_ok`, `last_inference_at`, `last_inference_error`

Use **Test AI Connection** (`POST /api/v2/assistant/test`) to run a real `/api/chat` inference check.

## 4. Safety & Fallback
- Zero LLM-generated SQL: all telemetry is retrieved via controlled, parameterized Python queries in `websentinel/assistant.py`.
- If Ollama is unreachable, has no models, or times out, `/api/v2/assistant/query` returns `mode: "deterministic_fallback"` with `observed_facts` from SQLite and the exact `inference_error`.
