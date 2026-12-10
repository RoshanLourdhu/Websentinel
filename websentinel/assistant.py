"""Local AI Website Assistant with real Ollama model discovery, /api/chat inference, and safe DB grounding."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from typing import Any
import httpx

from websentinel.alerts import list_alerts
from websentinel.analytics import get_dashboard_overview, get_target_details
from websentinel.benchmark_ml import get_external_benchmark_status
from websentinel.dataset import get_dataset_quality_and_readiness
from websentinel.incidents import get_incident_metrics, list_incidents
from websentinel.ml import get_recent_predictions
from websentinel.storage import get_connection, get_targets

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_TIMEOUT_SEC = 120


def get_app_settings(db_path: Path) -> dict[str, str]:
    """Load persisted key/value settings from app_settings."""
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT key, value FROM app_settings;").fetchall()
    return {r["key"]: r["value"] for r in rows}


def set_app_setting(db_path: Path, key: str, value: str) -> None:
    """Upsert a setting in app_settings."""
    now = datetime.now(timezone.utc).isoformat()
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO app_settings(key, value, updated_at) VALUES(?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at;",
            (key, value, now),
        )


def _resolve_ollama_config(db_path: Path) -> tuple[str, str | None, int]:
    """Resolve Ollama base URL, configured model, and inference timeout."""
    saved = get_app_settings(db_path)
    url = (saved.get("ollama_url") or os.getenv("WEBSENTINEL_OLLAMA_URL") or DEFAULT_OLLAMA_URL).rstrip("/")
    model = saved.get("ollama_model") or os.getenv("WEBSENTINEL_OLLAMA_MODEL") or None
    timeout_raw = saved.get("ollama_timeout_sec") or os.getenv("WEBSENTINEL_OLLAMA_TIMEOUT_SEC") or str(DEFAULT_OLLAMA_TIMEOUT_SEC)
    try:
        timeout_sec = max(10, min(300, int(timeout_raw)))
    except ValueError:
        timeout_sec = DEFAULT_OLLAMA_TIMEOUT_SEC
    return url, model, timeout_sec


def discover_ollama_models(base_url: str) -> dict[str, Any]:
    """Query Ollama /api/tags to discover actually installed models."""
    try:
        with httpx.Client(timeout=3.0) as client:
            resp = client.get(f"{base_url}/api/tags")
            if resp.status_code != 200:
                return {
                    "server_reachable": False,
                    "models": [],
                    "error": f"Ollama /api/tags returned HTTP {resp.status_code}",
                }
            raw_models = resp.json().get("models") or []
            models = []
            for m in raw_models:
                name = m.get("name") or m.get("model")
                if not name:
                    continue
                details = m.get("details") or {}
                size_bytes = m.get("size") or 0
                models.append(
                    {
                        "name": name,
                        "size_gb": round(size_bytes / (1024 ** 3), 2) if size_bytes else None,
                        "parameter_size": details.get("parameter_size"),
                        "quantization": details.get("quantization_level"),
                    }
                )
            return {"server_reachable": True, "models": models, "error": None}
    except Exception as exc:
        return {"server_reachable": False, "models": [], "error": str(exc)}


def get_assistant_status(db_path: Path) -> dict[str, Any]:
    """Return separated Ollama server, model installation, and last inference diagnostics."""
    url, configured_model, timeout_sec = _resolve_ollama_config(db_path)
    disc = discover_ollama_models(url)
    installed_names = [m["name"] for m in disc["models"]]

    selected_model = configured_model
    # Auto-select first installed model only if no model was explicitly configured
    if disc["server_reachable"] and not selected_model and installed_names:
        selected_model = installed_names[0]
        set_app_setting(db_path, "ollama_model", selected_model)

    selected_installed = bool(selected_model and selected_model in installed_names)

    with get_connection(db_path) as conn:
        last_row = conn.execute(
            "SELECT model_name, inference_ok, error_message, created_at "
            "FROM ai_interactions WHERE mode IN ('ollama', 'ollama_error', 'ollama_test') "
            "ORDER BY id DESC LIMIT 1;"
        ).fetchone()

    setup_instruction = None
    if not disc["server_reachable"]:
        setup_instruction = f"Start Ollama locally on {url} (e.g. `ollama serve`)."
    elif not installed_names:
        setup_instruction = "No Ollama models installed. Pull a model (e.g. `ollama pull llama3`) after verifying disk space."
    elif not selected_installed:
        setup_instruction = f"Configured model '{selected_model}' is not installed. Select one of: {', '.join(installed_names)}."

    return {
        "server_reachable": disc["server_reachable"],
        "base_url": url,
        "timeout_sec": timeout_sec,
        "models_available": disc["models"],
        "selected_model": selected_model,
        "selected_model_installed": selected_installed,
        "discovery_error": disc["error"],
        "inference_tested": last_row is not None,
        "last_inference_ok": bool(last_row["inference_ok"]) if last_row else None,
        "last_inference_at": last_row["created_at"] if last_row else None,
        "last_inference_error": last_row["error_message"] if last_row else None,
        "setup_instruction": setup_instruction,
    }


def _record_interaction(
    db_path: Path,
    target_id: int | None,
    question: str,
    mode: str,
    model_name: str | None,
    inference_ok: bool,
    latency_ms: float | None,
    error_message: str | None,
) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO ai_interactions("
            "target_id, question, mode, model_name, inference_ok, latency_ms, error_message, created_at"
            ") VALUES(?, ?, ?, ?, ?, ?, ?, ?);",
            (
                target_id,
                question[:500],
                mode,
                model_name,
                1 if inference_ok else 0,
                latency_ms,
                error_message,
                datetime.now(timezone.utc).isoformat(),
            ),
        )


def _call_ollama_chat(
    base_url: str,
    model: str,
    messages: list[dict[str, str]],
    timeout_sec: int,
) -> tuple[str, float]:
    """Execute a real /api/chat inference request with stream=false."""
    t0 = time.monotonic()
    with httpx.Client(timeout=float(timeout_sec)) as client:
        resp = client.post(
            f"{base_url}/api/chat",
            json={
                "model": model,
                "messages": messages,
                "stream": False,
                "keep_alive": "15m",
            },
        )
        elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
        if resp.status_code != 200:
            raise RuntimeError(f"Ollama /api/chat HTTP {resp.status_code}: {resp.text[:200]}")
        payload = resp.json()
        content = ((payload.get("message") or {}).get("content") or "").strip()
        if not content:
            raise RuntimeError("Ollama returned an empty message content")
        return content, elapsed_ms


def test_ollama_connection(db_path: Path) -> dict[str, Any]:
    """Run a real end-to-end /api/chat inference test against the selected installed model."""
    status = get_assistant_status(db_path)
    if not status["server_reachable"]:
        err = status["discovery_error"] or "Ollama server is not reachable"
        _record_interaction(db_path, None, "[connection_test]", "ollama_error", status["selected_model"], False, None, err)
        return {"ok": False, "model": status["selected_model"], "latency_ms": None, "response": None, "error": err}

    if not status["selected_model_installed"]:
        err = status["setup_instruction"] or "No installed Ollama model selected"
        _record_interaction(db_path, None, "[connection_test]", "ollama_error", status["selected_model"], False, None, err)
        return {"ok": False, "model": status["selected_model"], "latency_ms": None, "response": None, "error": err}

    model = status["selected_model"]
    try:
        reply, latency_ms = _call_ollama_chat(
            base_url=status["base_url"],
            model=model,
            messages=[{"role": "user", "content": "Respond with exactly: WebSentinel AI ready."}],
            timeout_sec=status["timeout_sec"],
        )
        _record_interaction(db_path, None, "[connection_test]", "ollama_test", model, True, latency_ms, None)
        return {"ok": True, "model": model, "latency_ms": latency_ms, "response": reply, "error": None}
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
        _record_interaction(db_path, None, "[connection_test]", "ollama_error", model, False, None, err)
        return {"ok": False, "model": model, "latency_ms": None, "response": None, "error": err}


def _gather_grounded_context(
    db_path: Path,
    question: str,
    target_id: int | None = None,
) -> dict[str, Any]:
    """Execute strictly controlled, parameterized read queries (never arbitrary SQL)."""
    q_lower = question.lower()
    targets = get_targets(db_path)

    matched_ids: list[int] = []
    if target_id is not None:
        matched_ids.append(target_id)
    for t in targets:
        if t["id"] not in matched_ids and (
            t["name"].lower() in q_lower or t["url"].lower() in q_lower
        ):
            matched_ids.append(t["id"])

    overview = get_dashboard_overview(db_path, range_key="7d")
    summary_rows = overview["targets_summary"]
    with_latency = [r for r in summary_rows if r["avg_ms"] is not None]
    with_uptime = [r for r in summary_rows if r["uptime_pct"] is not None]

    lowest_latency = min(with_latency, key=lambda r: r["avg_ms"]) if with_latency else None
    highest_latency = max(with_latency, key=lambda r: r["avg_ms"]) if with_latency else None
    highest_uptime = max(with_uptime, key=lambda r: r["uptime_pct"]) if with_uptime else None
    offline_sites = [r for r in summary_rows if r["state"] == "offline"]

    primary_tid = matched_ids[0] if matched_ids else None
    incidents = list_incidents(db_path, status="all", target_id=primary_tid, limit=10)
    inc_metrics = get_incident_metrics(db_path, target_id=primary_tid)
    alerts = list_alerts(db_path, target_id=primary_tid, limit=10)
    readiness = get_dataset_quality_and_readiness(db_path)
    anomalies = get_recent_predictions(db_path, target_id=primary_tid, anomalies_only=True, limit=10)

    focused_targets = [
        get_target_details(db_path, tid, range_key="7d")
        for tid in matched_ids[:2]
    ]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overview_7d": {
            "total_websites": overview["total_websites"],
            "online": overview["online_websites"],
            "offline": overview["offline_websites"],
            "paused": overview["paused_websites"],
            "average_uptime_pct": overview["average_uptime"],
            "average_response_ms": overview["average_response_time"],
            "lowest_latency_site": lowest_latency,
            "highest_latency_site": highest_latency,
            "highest_uptime_site": highest_uptime,
            "offline_websites": offline_sites,
            "slow_websites": overview["slow_websites"],
            "ssl_warnings": overview["ssl_warnings"],
        },
        "incident_metrics": inc_metrics,
        "recent_incidents": incidents[:5],
        "recent_alerts": alerts[:5],
        "recent_anomalies": anomalies[:5],
        "dataset_readiness": {
            "total_records": readiness["total_records"],
            "span_days": readiness["collection_period"]["span_days"],
            "failure_percentage": readiness["failure_percentage"],
            "isolation_forest_ready": readiness["model_readiness"]["isolation_forest"]["ready"],
            "forecasting_ready": readiness["model_readiness"]["forecasting"]["ready"],
        },
        "external_benchmark_model": (
            lambda b: {
                "model_id": b.get("model_id"),
                "status": b.get("status"),
                "label": b.get("label"),
                "evaluation": b.get("evaluation"),
            }
        )(get_external_benchmark_status()),
        "focused_targets": [
            {
                "name": td["target"]["name"],
                "url": td["target"]["url"],
                "status": td["status"],
                "performance": {
                    "uptime_pct": td["performance"]["uptime_pct"],
                    "avg_ms": td["performance"]["avg_ms"],
                    "p95_ms": td["performance"]["p95_ms"],
                    "p99_ms": td["performance"]["p99_ms"],
                },
                "network_averages": td["network"]["averages"],
                "ssl": td["security"],
            }
            for td in focused_targets
            if td is not None
        ],
    }


def _build_deterministic_summary(context: dict[str, Any]) -> tuple[str, list[str]]:
    """Build a factual summary and investigation steps directly from DB context."""
    ov = context["overview_7d"]
    facts = [
        f"Fleet status (7d): {ov['online']}/{ov['total_websites']} online, "
        f"{ov['offline']} offline, {ov['paused']} paused.",
        f"Average uptime: {ov['average_uptime_pct']}% | Average latency: {ov['average_response_ms']} ms.",
    ]
    if ov["lowest_latency_site"]:
        s = ov["lowest_latency_site"]
        facts.append(f"Lowest latency: {s['name']} ({s['avg_ms']} ms).")
    if ov["highest_latency_site"]:
        s = ov["highest_latency_site"]
        facts.append(f"Highest latency: {s['name']} ({s['avg_ms']} ms).")
    if ov["ssl_warnings"]:
        names = ", ".join(f"{w['name']} ({w['tls_days_remaining']}d)" for w in ov["ssl_warnings"][:3])
        facts.append(f"SSL expiry warnings: {names}.")
    if ov["slow_websites"]:
        names = ", ".join(f"{s['name']} ({s['total_ms']}ms)" for s in ov["slow_websites"][:3])
        facts.append(f"Slow targets exceeding threshold: {names}.")
    if context["recent_incidents"]:
        inc = context["recent_incidents"][0]
        facts.append(f"Latest incident: #{inc['id']} {inc['target_name']} ({inc['status']}) — {inc['summary']}.")
    if context["recent_alerts"]:
        al = context["recent_alerts"][0]
        facts.append(f"Latest alert: #{al['id']} [{al['severity']}] {al['message']}")

    steps = [
        "Inspect Website Intelligence and Network Intelligence to isolate DNS, TCP, TLS, or TTFB bottlenecks.",
        "Review Incident Management and Alert Centre for recurring HTTP/network errors or expiring SSL certificates.",
    ]
    return " ".join(facts), steps


def ask_assistant(
    db_path: Path,
    question: str,
    target_id: int | None = None,
) -> dict[str, Any]:
    """Answer a monitoring question using grounded DB queries and real Ollama /api/chat inference."""
    clean_q = (question or "").strip()
    if not clean_q:
        raise ValueError("Question cannot be empty")
    if len(clean_q) > 1000:
        raise ValueError("Question exceeds maximum length of 1000 characters")

    context = _gather_grounded_context(db_path, clean_q, target_id=target_id)
    factual_summary, steps = _build_deterministic_summary(context)
    status = get_assistant_status(db_path)

    ai_interpretation = None
    inference_error = None
    inference_latency_ms = None
    mode = "deterministic_fallback"
    used_model = None

    if status["server_reachable"] and status["selected_model_installed"]:
        model = status["selected_model"]
        system_prompt = (
            "You are WebSentinel Assistant, a website reliability analyst. "
            "Answer ONLY using the provided JSON telemetry from WebSentinel's SQLite database. "
            "Distinguish live WebSentinel measurements, historical WebSentinel measurements, "
            "external website observations, and the separate external NAB benchmark model. "
            "Never describe an NAB benchmark anomaly as a WebSentinel website incident. "
            "Never invent measurements, timestamps, SSL dates, or incidents. "
            "If WebSentinel data is insufficient for ML or forecasting, state that honestly. "
            "Clearly separate Observed Facts from Interpretation and Recommended Investigation Steps."
        )
        user_prompt = f"Telemetry JSON:\n{json.dumps(context, default=str)}\n\nQuestion: {clean_q}"
        try:
            ai_interpretation, inference_latency_ms = _call_ollama_chat(
                base_url=status["base_url"],
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                timeout_sec=status["timeout_sec"],
            )
            mode = "ollama"
            used_model = model
            _record_interaction(db_path, target_id, clean_q, "ollama", model, True, inference_latency_ms, None)
        except Exception as exc:
            inference_error = f"{type(exc).__name__}: {exc}"
            _record_interaction(db_path, target_id, clean_q, "ollama_error", model, False, None, inference_error)
    else:
        inference_error = status["setup_instruction"]

    return {
        "question": clean_q,
        "mode": mode,
        "ollama_reachable": status["server_reachable"],
        "selected_model": status["selected_model"],
        "model": used_model,
        "inference_latency_ms": inference_latency_ms,
        "inference_error": inference_error,
        "observed_facts": factual_summary,
        "ai_interpretation": ai_interpretation,
        "recommended_steps": steps,
        "supporting_context": context,
        "limitations": (
            f"Ollama-generated analysis using {used_model} grounded in WebSentinel SQLite telemetry."
            if mode == "ollama"
            else f"Showing deterministic telemetry summary ({inference_error or 'Ollama unavailable'})."
        ),
    }
