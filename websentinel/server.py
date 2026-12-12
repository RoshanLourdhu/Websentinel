"""FastAPI application and HTTP endpoints for WebSentinel."""

from contextlib import asynccontextmanager
import csv
import io
from typing import Literal, Optional
import webbrowser

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import uvicorn

from websentinel.alerts import (
    create_notification_channel,
    dispatch_to_channels,
    get_alert_by_id,
    get_smtp_env_status,
    list_alert_rules,
    list_alerts,
    list_notification_channels,
    list_notification_history,
    send_test_email,
    update_alert_rule,
    update_alert_status,
)
from websentinel.analytics import (
    get_dashboard_overview,
    get_filtered_csv_rows,
    get_reports_summary,
    get_target_details,
    get_target_network,
    get_target_performance,
    get_target_security,
)
from websentinel.assessor import assess_target, get_latest_assessment, verify_candidate_url
from websentinel.assistant import (
    ask_assistant,
    get_app_settings,
    get_assistant_status,
    set_app_setting,
    test_ollama_connection,
)
from websentinel.benchmark_ml import get_external_benchmark_status, train_external_benchmark_model
from websentinel.config import ROOT_DIR, Settings
from websentinel.dataset import get_dataset_quality_and_readiness, get_dataset_records, prune_old_records
from websentinel.db import INTEGRITY_ERRORS, close_all_pools, is_postgres_target
from websentinel.external import (
    get_external_measurements,
    list_external_sources,
    list_tranco_catalog,
    set_external_source_enabled,
    sync_crux,
    sync_http_archive_baseline,
    sync_ripe_atlas,
    sync_tranco_top_sites,
)
from websentinel.incidents import (
    get_incident_by_id,
    get_incident_metrics,
    list_incidents,
    update_incident_status,
)
from websentinel.migrations import init_db
from websentinel.ml import (
    forecast_target_latency,
    get_ml_status,
    get_recent_predictions,
    predict_anomalies,
    train_isolation_forest,
)
from websentinel.scheduler import SweepScheduler
from websentinel.security import UnsafeTargetError, validate_target_url
from websentinel.storage import (
    create_target,
    delete_target,
    find_existing_target_by_url,
    get_csv_rows,
    get_schema_version,
    get_snapshot,
    get_target_by_id,
    get_targets,
    insert_checks,
    update_target,
)

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value: object) -> object:
    """Neutralize CSV formula injection on string cells."""
    if isinstance(value, str) and value.startswith(_CSV_FORMULA_PREFIXES):
        return f"'{value}"
    return value


class TargetVerify(BaseModel):
    """Payload for verifying a candidate website URL before adding."""

    url: str = Field(..., min_length=1, max_length=2048)
    check_reachability: bool = True


class TargetCreate(BaseModel):
    """Payload for creating a monitored website target."""

    url: str = Field(..., min_length=1, max_length=2048)
    name: Optional[str] = Field(default=None, max_length=120)
    method: Literal["GET", "HEAD"] = "GET"
    interval_sec: int = Field(default=300, ge=60, le=86400)
    timeout_sec: int = Field(default=10, ge=1, le=30)
    expected_status: int = Field(default=200, ge=100, le=599)
    expected_keyword: Optional[str] = Field(default=None, max_length=500)
    retry_count: int = Field(default=1, ge=0, le=5)
    tls_warn_days: int = Field(default=30, ge=1, le=365)
    latency_warn_ms: int = Field(default=1000, ge=50, le=60000)
    enabled: bool = True


class TargetUpdate(BaseModel):
    """Payload for updating or pausing/resuming a monitored website target."""

    url: Optional[str] = Field(default=None, min_length=1, max_length=2048)
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    method: Optional[Literal["GET", "HEAD"]] = None
    interval_sec: Optional[int] = Field(default=None, ge=60, le=86400)
    timeout_sec: Optional[int] = Field(default=None, ge=1, le=30)
    expected_status: Optional[int] = Field(default=None, ge=100, le=599)
    expected_keyword: Optional[str] = Field(default=None, max_length=500)
    retry_count: Optional[int] = Field(default=None, ge=0, le=5)
    tls_warn_days: Optional[int] = Field(default=None, ge=1, le=365)
    latency_warn_ms: Optional[int] = Field(default=None, ge=50, le=60000)
    enabled: Optional[bool] = None


class IncidentUpdate(BaseModel):
    """Payload for acknowledging or resolving an incident."""

    status: Literal["open", "acknowledged", "resolved"]


class AlertUpdate(BaseModel):
    """Payload for acknowledging or resolving an alert."""

    status: Literal["open", "acknowledged", "resolved"]


class AlertRuleUpdate(BaseModel):
    """Payload for updating an alert rule."""

    severity: Optional[Literal["critical", "high", "medium", "low", "informational"]] = None
    threshold_value: Optional[float] = None
    consecutive_count: Optional[int] = Field(default=None, ge=1, le=20)
    cooldown_sec: Optional[int] = Field(default=None, ge=0, le=86400)
    enabled: Optional[bool] = None


class NotificationChannelCreate(BaseModel):
    """Payload for configuring an email or webhook notification channel."""

    name: str = Field(..., min_length=1, max_length=100)
    channel_type: Literal["email", "webhook"]
    config: dict
    enabled: bool = True


class NotificationTestRequest(BaseModel):
    """Optional payload for testing notification channels or direct SMTP."""

    mode: Literal["channels", "smtp"] = "channels"
    to_email: Optional[str] = None


class AssistantQuery(BaseModel):
    """Payload for querying the local AI Website Assistant."""

    question: str = Field(..., min_length=1, max_length=1000)
    target_id: Optional[int] = None


class SettingsUpdate(BaseModel):
    """Payload for updating persisted application settings."""

    ollama_url: Optional[str] = Field(default=None, max_length=300)
    ollama_model: Optional[str] = Field(default=None, max_length=120)
    ollama_timeout_sec: Optional[int] = Field(default=None, ge=10, le=300)


class ExternalSourceToggle(BaseModel):
    """Payload for enabling/disabling an external dataset source."""

    enabled: bool


def create_app(
    settings: Optional[Settings] = None,
    start_scheduler: bool = True,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or Settings.from_env()
    db_target = cfg.db_target
    scheduler = SweepScheduler(
        db_path=db_target,
        interval_sec=cfg.interval_sec,
        http_timeout_sec=cfg.http_timeout_sec,
        tls_timeout_sec=cfg.tls_timeout_sec,
        max_workers=cfg.max_workers,
        max_redirects=cfg.max_redirects,
        max_response_bytes=cfg.max_response_bytes,
        allow_private_targets=cfg.allow_private_targets,
        allowed_ports=cfg.allowed_ports,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(db_target)
        app.state.settings = cfg
        app.state.scheduler = scheduler
        if start_scheduler:
            scheduler.start()
        try:
            yield
        finally:
            scheduler.stop()
            close_all_pools()

    app = FastAPI(title="WebSentinel", version="2.0.0-phase2", lifespan=lifespan)

    @app.middleware("http")
    async def read_only_demo_guard(request: Request, call_next):
        if cfg.read_only_demo and request.method not in ("GET", "HEAD", "OPTIONS"):
            path = request.url.path
            safe_demo_post = (
                path == "/api/v2/targets/verify"
                or path == "/api/v2/assistant/query"
                or path == "/api/v2/assistant/test"
                or (path.startswith("/api/v2/targets/") and path.endswith("/check"))
            )
            token_ok = bool(cfg.admin_token) and request.headers.get("X-Admin-Token") == cfg.admin_token
            if not safe_demo_post and not token_ok:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Read-only public demo mode: administrative changes are disabled."},
                )
        return await call_next(request)

    static_dir = ROOT_DIR / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/", response_class=HTMLResponse)
    def get_dashboard() -> HTMLResponse:
        if not cfg.index_path.exists():
            raise HTTPException(status_code=500, detail="Dashboard index.html not found")
        return HTMLResponse(content=cfg.index_path.read_text(encoding="utf-8"))

    @app.get("/api")
    def get_api_snapshot() -> dict:
        return get_snapshot(db_target, running=scheduler.is_running)

    @app.post("/check")
    def post_check() -> dict:
        scheduler.trigger_sweep()
        return {}

    @app.get("/report.csv")
    def get_report_csv() -> Response:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(
            ["site", "UTC timestamp", "HTTP code", "response ms", "success", "error", "TLS days"]
        )
        for row in get_csv_rows(db_target):
            writer.writerow([_csv_safe(cell) for cell in row])
        return Response(content=out.getvalue(), media_type="text/csv")

    @app.get("/healthz")
    def get_healthz() -> JSONResponse:
        try:
            version = get_schema_version(db_target)
            return JSONResponse(
                status_code=200,
                content={
                    "status": "ok",
                    "db": "ok",
                    "backend": "postgresql" if is_postgres_target(db_target) else "sqlite",
                    "schema_version": version,
                    "running": scheduler.is_running,
                    "scheduler": scheduler.get_status(),
                    "registered_jobs": len(get_targets(db_target, enabled=True)),
                },
            )
        except Exception as exc:
            return JSONResponse(
                status_code=503,
                content={"status": "error", "db": str(exc)},
            )

    @app.get("/api/v2/targets")
    def list_targets(
        enabled: Optional[bool] = Query(default=None),
        search: Optional[str] = Query(default=None),
    ) -> dict:
        return {"targets": get_targets(db_target, enabled=enabled, search=search)}

    @app.post("/api/v2/targets/verify")
    def verify_target_endpoint(payload: TargetVerify) -> dict:
        return verify_candidate_url(
            db_target,
            payload.url,
            settings=cfg,
            check_reachability=payload.check_reachability,
        )

    @app.post("/api/v2/targets", status_code=201)
    def add_target(payload: TargetCreate) -> dict:
        try:
            validated = validate_target_url(
                payload.url,
                allow_private=cfg.allow_private_targets,
                allowed_ports=cfg.allowed_ports,
                resolve_dns=True,
            )
        except UnsafeTargetError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        existing = find_existing_target_by_url(db_target, validated.url)
        if existing:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Website already exists: {existing['url']} "
                    f"(status: {existing['monitoring_status']})."
                ),
            )

        data = payload.model_dump()
        data["url"] = validated.url
        try:
            created = create_target(db_target, data)
        except INTEGRITY_ERRORS as exc:
            raise HTTPException(status_code=409, detail="Website already exists") from exc
        return {"target": created}

    @app.get("/api/v2/targets/{target_id}")
    def get_single_target(target_id: int) -> dict:
        target = get_target_by_id(db_target, target_id)
        if not target:
            raise HTTPException(status_code=404, detail="Target not found")
        return {"target": target}

    @app.patch("/api/v2/targets/{target_id}")
    def patch_target(target_id: int, payload: TargetUpdate) -> dict:
        existing = get_target_by_id(db_target, target_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Target not found")

        updates = payload.model_dump(exclude_unset=True)
        if "url" in updates and updates["url"] is not None:
            try:
                validated = validate_target_url(
                    updates["url"],
                    allow_private=cfg.allow_private_targets,
                    allowed_ports=cfg.allowed_ports,
                    resolve_dns=True,
                )
            except UnsafeTargetError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            updates["url"] = validated.url

        try:
            updated = update_target(db_target, target_id, updates)
        except INTEGRITY_ERRORS as exc:
            raise HTTPException(status_code=409, detail="Target URL already exists") from exc
        return {"target": updated}

    @app.delete("/api/v2/targets/{target_id}")
    def remove_target(target_id: int) -> dict:
        deleted = delete_target(db_target, target_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Target not found")
        return {"deleted": True, "id": target_id}

    @app.post("/api/v2/targets/{target_id}/check")
    def check_single_target(target_id: int) -> dict:
        target = get_target_by_id(db_target, target_id)
        if not target:
            raise HTTPException(status_code=404, detail="Target not found")
        row = scheduler._safe_probe(target, sweep_id="manual")
        insert_checks(db_target, [row])
        return {"check": row}

    @app.post("/api/v2/targets/{target_id}/assess")
    def run_target_assessment(target_id: int) -> dict:
        target = get_target_by_id(db_target, target_id)
        if not target:
            raise HTTPException(status_code=404, detail="Target not found")
        return {"assessment": assess_target(db_target, target, settings=cfg)}

    @app.get("/api/v2/targets/{target_id}/assessment")
    def read_target_assessment(target_id: int) -> dict:
        target = get_target_by_id(db_target, target_id)
        if not target:
            raise HTTPException(status_code=404, detail="Target not found")
        assessment = get_latest_assessment(db_target, target_id)
        if not assessment:
            raise HTTPException(status_code=404, detail="No assessment found for target")
        return {"assessment": assessment}

    @app.get("/api/v2/dashboard")
    def v2_dashboard(range: str = Query(default="24h")) -> dict:
        try:
            return get_dashboard_overview(db_target, range_key=range, running=scheduler.is_running)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v2/dashboard/incidents")
    def v2_dashboard_incidents() -> dict:
        open_list = list_incidents(db_target, status="open", limit=20)
        ack_list = list_incidents(db_target, status="acknowledged", limit=20)
        resolved_list = list_incidents(db_target, status="resolved", limit=10)
        return {
            "active_incidents": open_list + ack_list,
            "recent_resolved": resolved_list,
            "metrics": get_incident_metrics(db_target),
        }

    @app.get("/api/v2/incidents")
    def v2_list_incidents(
        status: str = Query(default="all"),
        target_id: Optional[int] = Query(default=None),
        limit: int = Query(default=100, ge=1, le=500),
    ) -> dict:
        if status not in ("all", "open", "acknowledged", "resolved"):
            raise HTTPException(status_code=422, detail="Invalid incident status filter")
        return {
            "incidents": list_incidents(db_target, status=status, target_id=target_id, limit=limit),
            "metrics": get_incident_metrics(db_target, target_id=target_id),
        }

    @app.get("/api/v2/incidents/{incident_id}")
    def v2_get_incident(incident_id: int) -> dict:
        inc = get_incident_by_id(db_target, incident_id)
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found")
        return {"incident": inc}

    @app.patch("/api/v2/incidents/{incident_id}")
    def v2_patch_incident(incident_id: int, payload: IncidentUpdate) -> dict:
        inc = update_incident_status(db_target, incident_id, payload.status)
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found")
        return {"incident": inc}

    @app.get("/api/v2/targets/{target_id}/performance")
    def v2_target_performance(
        target_id: int,
        range: str = Query(default="24h"),
        start: Optional[str] = Query(default=None),
        end: Optional[str] = Query(default=None),
    ) -> dict:
        if not get_target_by_id(db_target, target_id):
            raise HTTPException(status_code=404, detail="Target not found")
        try:
            return get_target_performance(db_target, target_id, range_key=range, start=start, end=end)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v2/targets/{target_id}/network")
    def v2_target_network(
        target_id: int,
        range: str = Query(default="24h"),
        start: Optional[str] = Query(default=None),
        end: Optional[str] = Query(default=None),
    ) -> dict:
        if not get_target_by_id(db_target, target_id):
            raise HTTPException(status_code=404, detail="Target not found")
        try:
            return get_target_network(db_target, target_id, range_key=range, start=start, end=end)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v2/targets/{target_id}/security")
    def v2_target_security(target_id: int) -> dict:
        sec = get_target_security(db_target, target_id)
        if not sec:
            raise HTTPException(status_code=404, detail="Target not found")
        return sec

    @app.get("/api/v2/targets/{target_id}/details")
    def v2_target_details(
        target_id: int,
        range: str = Query(default="24h"),
    ) -> dict:
        try:
            details = get_target_details(db_target, target_id, range_key=range)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not details:
            raise HTTPException(status_code=404, detail="Target not found")
        return details

    @app.get("/api/v2/reports/summary")
    def v2_reports_summary(
        target_id: Optional[int] = Query(default=None),
        start: Optional[str] = Query(default=None),
        end: Optional[str] = Query(default=None),
    ) -> dict:
        try:
            return {"summary": get_reports_summary(db_target, target_id=target_id, start=start, end=end)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v2/reports/export.csv")
    def v2_reports_export_csv(
        target_id: Optional[int] = Query(default=None),
        start: Optional[str] = Query(default=None),
        end: Optional[str] = Query(default=None),
    ) -> Response:
        try:
            rows = get_filtered_csv_rows(db_target, target_id=target_id, start=start, end=end)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(
            [
                "site",
                "UTC timestamp",
                "HTTP code",
                "dns ms",
                "tcp ms",
                "tls ms",
                "ttfb ms",
                "total ms",
                "success",
                "resolved ip",
                "redirects",
                "response bytes",
                "error type",
                "error",
                "TLS days",
                "TLS protocol",
                "TLS issuer",
            ]
        )
        for row in rows:
            writer.writerow([_csv_safe(cell) for cell in row])
        return Response(content=out.getvalue(), media_type="text/csv")

    @app.get("/api/v2/alerts")
    def v2_list_alerts(
        status: str = Query(default="all"),
        severity: str = Query(default="all"),
        target_id: Optional[int] = Query(default=None),
        limit: int = Query(default=100, ge=1, le=500),
    ) -> dict:
        return {
            "alerts": list_alerts(
                db_target, status=status, severity=severity, target_id=target_id, limit=limit
            )
        }

    @app.get("/api/v2/alerts/{alert_id}")
    def v2_get_alert(alert_id: int) -> dict:
        alert = get_alert_by_id(db_target, alert_id)
        if not alert:
            raise HTTPException(status_code=404, detail="Alert not found")
        return {"alert": alert}

    @app.patch("/api/v2/alerts/{alert_id}")
    def v2_patch_alert(alert_id: int, payload: AlertUpdate) -> dict:
        alert = update_alert_status(db_target, alert_id, payload.status)
        if not alert:
            raise HTTPException(status_code=404, detail="Alert not found")
        return {"alert": alert}

    @app.get("/api/v2/alert-rules")
    def v2_list_alert_rules() -> dict:
        return {"rules": list_alert_rules(db_target)}

    @app.patch("/api/v2/alert-rules/{rule_id}")
    def v2_patch_alert_rule(rule_id: int, payload: AlertRuleUpdate) -> dict:
        rule = update_alert_rule(db_target, rule_id, payload.model_dump(exclude_unset=True))
        if not rule:
            raise HTTPException(status_code=404, detail="Alert rule not found")
        return {"rule": rule}

    @app.get("/api/v2/notifications")
    def v2_list_notifications() -> dict:
        return {
            "channels": list_notification_channels(db_target),
            "smtp_status": get_smtp_env_status(),
            "rules": list_alert_rules(db_target),
            "history": list_notification_history(db_target),
        }

    @app.post("/api/v2/notifications", status_code=201)
    def v2_create_notification(payload: NotificationChannelCreate) -> dict:
        try:
            ch = create_notification_channel(
                db_target,
                name=payload.name,
                channel_type=payload.channel_type,
                config=payload.config,
                enabled=payload.enabled,
            )
            return {"channel": ch}
        except (UnsafeTargetError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v2/notifications/test")
    def v2_test_notifications(payload: Optional[NotificationTestRequest] = None) -> dict:
        if payload and payload.mode == "smtp":
            return send_test_email(to_email=payload.to_email)
        sample = {
            "id": None,
            "target_id": 1,
            "alert_type": "test_notification",
            "severity": "informational",
            "message": "WebSentinel test notification",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        return dispatch_to_channels(db_target, sample, settings=cfg, max_retries=1)

    @app.get("/api/v2/dataset/records")
    def v2_dataset_records(
        target_id: Optional[int] = Query(default=None),
        start: Optional[str] = Query(default=None),
        end: Optional[str] = Query(default=None),
        limit: int = Query(default=200, ge=1, le=2000),
    ) -> dict:
        try:
            return {
                "records": get_dataset_records(
                    db_target, target_id=target_id, start=start, end=end, limit=limit
                )
            }
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v2/dataset/readiness")
    def v2_dataset_readiness() -> dict:
        return get_dataset_quality_and_readiness(db_target)

    @app.get("/api/v2/external/sources")
    def v2_list_external_sources() -> dict:
        return {"sources": list_external_sources(db_target)}

    @app.patch("/api/v2/external/sources/{source_name}")
    def v2_toggle_external_source(source_name: str, payload: ExternalSourceToggle) -> dict:
        updated = set_external_source_enabled(db_target, source_name, payload.enabled)
        if not updated:
            raise HTTPException(status_code=404, detail="External source not found")
        return {"source": updated}

    @app.post("/api/v2/external/tranco/sync")
    def v2_sync_tranco(limit: int = Query(default=100, ge=1, le=100)) -> dict:
        return sync_tranco_top_sites(db_target, limit=limit)

    @app.get("/api/v2/external/tranco")
    def v2_list_tranco(
        search: Optional[str] = Query(default=None),
        limit: int = Query(default=100, ge=1, le=100),
    ) -> dict:
        return {"domains": list_tranco_catalog(db_target, search=search, limit=limit)}

    @app.get("/api/v2/external/{target_id}")
    def v2_external_measurements(target_id: int) -> dict:
        if not get_target_by_id(db_target, target_id):
            raise HTTPException(status_code=404, detail="Target not found")
        return get_external_measurements(db_target, target_id)

    @app.post("/api/v2/external/{target_id}/crux")
    def v2_sync_crux(target_id: int, form_factor: str = Query(default="ALL_FORM_FACTORS")) -> dict:
        if not get_target_by_id(db_target, target_id):
            raise HTTPException(status_code=404, detail="Target not found")
        return sync_crux(db_target, target_id, form_factor=form_factor)

    @app.post("/api/v2/external/{target_id}/ripe-atlas")
    def v2_sync_ripe_atlas(target_id: int) -> dict:
        if not get_target_by_id(db_target, target_id):
            raise HTTPException(status_code=404, detail="Target not found")
        return sync_ripe_atlas(db_target, target_id)

    @app.post("/api/v2/external/{target_id}/http-archive")
    def v2_sync_http_archive(target_id: int) -> dict:
        if not get_target_by_id(db_target, target_id):
            raise HTTPException(status_code=404, detail="Target not found")
        return sync_http_archive_baseline(db_target, target_id)

    @app.post("/api/v2/dataset/prune")
    def v2_prune_dataset(retention_days: int = Query(default=90, ge=7, le=3650)) -> dict:
        return prune_old_records(db_target, retention_days=retention_days)

    @app.get("/api/v2/ml/status")
    def v2_ml_status() -> dict:
        return get_ml_status(db_target)

    @app.get("/api/v2/ml/benchmark")
    def v2_ml_benchmark_status() -> dict:
        return get_external_benchmark_status()

    @app.post("/api/v2/ml/benchmark/train")
    def v2_ml_benchmark_train() -> dict:
        return train_external_benchmark_model()

    @app.post("/api/v2/ml/isolation-forest/train")
    def v2_train_isolation_forest() -> dict:
        return train_isolation_forest(db_target)

    @app.post("/api/v2/ml/isolation-forest/predict")
    def v2_predict_anomalies(limit: int = Query(default=100, ge=1, le=1000)) -> dict:
        return predict_anomalies(db_target, limit=limit)

    @app.get("/api/v2/ml/predictions")
    def v2_list_predictions(
        target_id: Optional[int] = Query(default=None),
        anomalies_only: bool = Query(default=False),
        limit: int = Query(default=100, ge=1, le=500),
    ) -> dict:
        return {
            "predictions": get_recent_predictions(
                db_target, target_id=target_id, anomalies_only=anomalies_only, limit=limit
            )
        }

    @app.get("/api/v2/ml/forecast/{target_id}")
    def v2_forecast_target(
        target_id: int,
        horizon_steps: int = Query(default=6, ge=1, le=24),
    ) -> dict:
        if not get_target_by_id(db_target, target_id):
            raise HTTPException(status_code=404, detail="Target not found")
        return forecast_target_latency(db_target, target_id, horizon_steps=horizon_steps)

    @app.get("/api/v2/assistant/status")
    def v2_assistant_status() -> dict:
        return get_assistant_status(db_target)

    @app.post("/api/v2/assistant/test")
    def v2_assistant_test() -> dict:
        return test_ollama_connection(db_target)

    @app.post("/api/v2/assistant/query")
    def v2_assistant_query(payload: AssistantQuery) -> dict:
        try:
            return ask_assistant(db_target, payload.question, target_id=payload.target_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v2/settings")
    def v2_get_settings() -> dict:
        saved = get_app_settings(db_target)
        assistant_st = get_assistant_status(db_target)
        return {
            "settings": {
                "ollama_url": saved.get("ollama_url", assistant_st["base_url"]),
                "ollama_model": assistant_st["selected_model"],
                "ollama_timeout_sec": assistant_st["timeout_sec"],
                "crux_api_configured": bool(__import__("os").getenv("WEBSENTINEL_CRUX_API_KEY")),
                "har_endpoint_configured": bool(__import__("os").getenv("WEBSENTINEL_HAR_ENDPOINT")),
                "smtp_password_configured": bool(__import__("os").getenv("WEBSENTINEL_SMTP_PASSWORD")),
                "webhook_secret_configured": bool(__import__("os").getenv("WEBSENTINEL_WEBHOOK_SECRET")),
            },
            "ollama": assistant_st,
        }

    @app.patch("/api/v2/settings")
    def v2_patch_settings(payload: SettingsUpdate) -> dict:
        updates = payload.model_dump(exclude_unset=True)
        for k, v in updates.items():
            if v is not None:
                set_app_setting(db_target, k, str(v))
        return v2_get_settings()

    return app


def main() -> None:
    """Launch WebSentinel via Uvicorn on the configured host and port."""
    cfg = Settings.from_env()
    app = create_app(cfg, start_scheduler=True)
    if cfg.open_browser:
        webbrowser.open(f"http://{cfg.host}:{cfg.port}")
    uvicorn.run(
        app,
        host=cfg.host,
        port=cfg.port,
        log_level="info",
        proxy_headers=True,
        timeout_graceful_shutdown=10,
    )


if __name__ == "__main__":
    main()
