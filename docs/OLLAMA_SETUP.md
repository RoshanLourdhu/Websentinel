# Local Ollama AI Assistant Setup

WebSentinel's AI Assistant (`websentinel/assistant.py`) uses a local Ollama server (`http://127.0.0.1:11434`) to answer reliability questions using grounded SQLite telemetry context.

## Features & Diagnostics

- **Live Model Discovery**: Queries `GET /api/tags` to list installed models instead of assuming a hardcoded tag exists.
- **Real Inference Test**: `POST /api/v2/assistant/test` sends a real `/api/chat` (`stream: false`) request with `120s` timeout and `keep_alive: "15m"` so cold model loads succeed reliably.
- **Separated Status States**: Reports `server_reachable`, `models_available`, `selected_model_installed`, `last_inference_ok`, and `last_error`.
- **Deterministic Fallback**: If Ollama is unreachable or fails, WebSentinel returns a deterministic telemetry summary and explicitly labels `mode: "deterministic_fallback"` rather than pretending AI inference succeeded.
- **Zero Arbitrary SQL**: The LLM never generates SQL or modifies database state; it receives structured read-only JSON context assembled by `_gather_grounded_context()`.

## Quick Setup

1. Install and start Ollama on `http://127.0.0.1:11434`.
2. Pull a local model (for example `ollama pull llama3:latest`).
3. Open **Settings** or **AI Assistant** in WebSentinel and click **Test AI Connection**.
