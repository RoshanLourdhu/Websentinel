"""Concurrent interval-aware sweep scheduler for WebSentinel."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import logging
from pathlib import Path
import threading
import time
import uuid

from websentinel.alerts import evaluate_alerts_for_check
from websentinel.incidents import evaluate_incident_for_check
from websentinel.prober import probe_target
from websentinel.storage import get_due_targets, get_targets, insert_checks

logger = logging.getLogger(__name__)


class SweepScheduler:
    """Coordinates periodic and on-demand monitoring sweeps."""

    def __init__(
        self,
        db_path: Path,
        interval_sec: int = 300,
        http_timeout_sec: int = 10,
        tls_timeout_sec: int = 5,
        max_workers: int = 6,
        max_redirects: int = 5,
        max_response_bytes: int = 1_048_576,
        allow_private_targets: bool = False,
        allowed_ports: tuple[int, ...] = (80, 443),
        tick_sec: int = 15,
    ) -> None:
        self.db_path = db_path
        self.interval_sec = interval_sec
        self.http_timeout_sec = http_timeout_sec
        self.tls_timeout_sec = tls_timeout_sec
        self.max_workers = max_workers
        self.max_redirects = max_redirects
        self.max_response_bytes = max_response_bytes
        self.allow_private_targets = allow_private_targets
        self.allowed_ports = allowed_ports
        self.tick_sec = tick_sec
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_tick_at: str | None = None
        self._last_sweep_at: str | None = None
        self._last_sweep_duration_ms: float | None = None
        self._total_sweeps: int = 0
        self._last_sweep_targets: int = 0

    @property
    def is_sweep_running(self) -> bool:
        """Return True if a sweep is currently in progress."""
        return self._lock.locked()

    @property
    def is_scheduler_active(self) -> bool:
        """Return True if the background scheduler thread is alive and not stopped."""
        return bool(self._thread and self._thread.is_alive() and not self._stop_event.is_set())

    @property
    def is_running(self) -> bool:
        """Return True if the background scheduler is active or a sweep is executing."""
        return self.is_scheduler_active or self.is_sweep_running

    def get_status(self) -> dict:
        """Return genuine runtime telemetry for the background scheduler."""
        return {
            "scheduler_active": self.is_scheduler_active,
            "sweep_in_progress": self.is_sweep_running,
            "tick_sec": self.tick_sec,
            "interval_sec": self.interval_sec,
            "last_tick_at": self._last_tick_at,
            "last_sweep_at": self._last_sweep_at,
            "last_sweep_duration_ms": self._last_sweep_duration_ms,
            "last_sweep_targets": self._last_sweep_targets,
            "total_sweeps": self._total_sweeps,
        }

    def _safe_probe(self, target: dict, sweep_id: str) -> dict:
        try:
            return probe_target(
                target,
                http_timeout=self.http_timeout_sec,
                tls_timeout=self.tls_timeout_sec,
                max_redirects=self.max_redirects,
                max_response_bytes=self.max_response_bytes,
                allow_private=self.allow_private_targets,
                allowed_ports=self.allowed_ports,
                sweep_id=sweep_id,
            )
        except Exception as exc:
            logger.exception("Unexpected probe failure for %s: %s", target.get("url"), exc)
            return {
                "target_id": target["id"],
                "sweep_id": sweep_id,
                "is_retry": 0,
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "status_code": 0,
                "is_up": 0,
                "error_type": "probe_exception",
                "error_message": str(exc),
            }

    def run_sweep(self, force: bool = True) -> bool:
        """Run a sweep across enabled (or due) targets; returns False if already running."""
        if not self._lock.acquire(blocking=False):
            return False
        try:
            t0 = time.perf_counter()
            now_iso = datetime.now(timezone.utc).isoformat()
            self._last_tick_at = now_iso
            targets = (
                get_targets(self.db_path, enabled=True)
                if force
                else get_due_targets(self.db_path, now_iso)
            )
            if not targets:
                return True
            sweep_id = uuid.uuid4().hex[:12]
            with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                rows = list(pool.map(lambda t: self._safe_probe(t, sweep_id), targets))
            inserted_ids = insert_checks(self.db_path, rows)
            self._last_sweep_at = datetime.now(timezone.utc).isoformat()
            self._last_sweep_duration_ms = round((time.perf_counter() - t0) * 1000, 1)
            self._last_sweep_targets = len(targets)
            self._total_sweeps += 1
            for target, check_row, check_id in zip(targets, rows, inserted_ids):
                inc_event = None
                try:
                    inc_event = evaluate_incident_for_check(self.db_path, target, check_row, check_id)
                except Exception as exc:
                    logger.exception("Incident evaluation error for %s: %s", target.get("url"), exc)
                try:
                    evaluate_alerts_for_check(self.db_path, target, check_row, incident_event=inc_event)
                except Exception as exc:
                    logger.exception("Alert evaluation error for %s: %s", target.get("url"), exc)
            return True
        finally:
            self._lock.release()

    def trigger_sweep(self) -> None:
        """Trigger a non-blocking background sweep across all enabled targets."""
        threading.Thread(target=lambda: self.run_sweep(force=True), daemon=True).start()

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.run_sweep(force=False)
            except Exception as exc:
                logger.exception("Sweep loop error: %s", exc)
            self._stop_event.wait(self.tick_sec)

    def start(self) -> None:
        """Start the background periodic sweep thread."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Signal the background sweep loop to stop."""
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
