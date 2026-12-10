import os
import tempfile
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from websentinel.alerts import get_smtp_env_status, send_test_email
from websentinel.analytics import get_target_performance
from websentinel.benchmark_ml import get_external_benchmark_status
from websentinel.config import ROOT_DIR, Settings
from websentinel.external import get_external_measurements
from websentinel.prober import probe_target_detailed
from websentinel.scheduler import SweepScheduler
from websentinel.server import create_app
from websentinel.storage import get_targets, insert_checks


class PhaseCorrectionsTestCase(unittest.TestCase):
    """Tests for data authenticity, redirects, external empty states, SMTP, NAB history, and scheduler."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "corrections_test.db"
        self.settings = Settings(
            db_path=self.db_path,
            index_path=ROOT_DIR / "index.html",
            open_browser=False,
        )
        self.app = create_app(self.settings, start_scheduler=False)
        self.client_cm = TestClient(self.app)
        self.client = self.client_cm.__enter__()
        self.targets = get_targets(self.db_path)

    def tearDown(self):
        self.client_cm.__exit__(None, None, None)
        self.tmpdir.cleanup()

    def test_independent_website_aggregation(self):
        t1, t2 = self.targets[0], self.targets[1]
        base = {
            "sweep_id": "test",
            "is_retry": 0,
            "resolved_ip": "93.184.216.34",
            "dns_ms": 5.0,
            "tcp_ms": 6.0,
            "tls_ms": 8.0,
            "ttfb_ms": 20.0,
            "redirect_count": 0,
            "response_bytes": 512,
            "tls_days_remaining": 60,
            "tls_protocol": "TLSv1.3",
            "tls_cipher": "AES",
            "tls_issuer": "CA",
            "error_type": None,
            "error_message": "",
        }
        insert_checks(
            self.db_path,
            [
                {**base, "target_id": t1["id"], "checked_at": "2026-12-10T10:00:00+00:00", "status_code": 200, "is_up": 1, "total_ms": 111.0},
                {**base, "target_id": t2["id"], "checked_at": "2026-12-10T10:00:00+00:00", "status_code": 503, "is_up": 0, "total_ms": None, "dns_ms": None, "tcp_ms": None, "tls_ms": None, "ttfb_ms": None, "error_type": "http_5xx", "error_message": "HTTP 503"},
            ],
        )
        p1 = get_target_performance(self.db_path, t1["id"], range_key="all")
        p2 = get_target_performance(self.db_path, t2["id"], range_key="all")
        self.assertEqual(p1["uptime_pct"], 100.0)
        self.assertEqual(p1["avg_ms"], 111.0)
        self.assertEqual(p2["uptime_pct"], 0.0)
        self.assertIsNone(p2["avg_ms"])

    def test_redirect_301_without_location_is_up_and_loop_categorized(self):
        class FakeResp:
            def __init__(self, status, headers):
                self.status = status
                self._headers = headers

            def getheader(self, name):
                return self._headers.get(name)

            def getheaders(self):
                return list(self._headers.items())

            def read(self, _n=None):
                return b"ok"

        class FakeConn:
            def __init__(self, resp):
                self._resp = resp
                self.sock = type("S", (), {"settimeout": lambda *a: None})()

            def request(self, *a, **kw):
                pass

            def getresponse(self):
                return self._resp

            def close(self):
                pass

        validated = SimpleNamespace(
            url="https://example.com/",
            scheme="https",
            hostname="example.com",
            port=443,
            resolved_ips=["93.184.216.34"],
        )
        with (
            patch("websentinel.prober.validate_target_url", return_value=validated),
            patch(
                "websentinel.prober._connect_validated_ips",
                return_value=("93.184.216.34", FakeConn(FakeResp(301, {})), 5.0, 8.0, {
                    "tls_protocol": "TLSv1.3", "tls_cipher": "AES", "tls_issuer": "CA",
                    "tls_days_remaining": 60, "tls_expires_at": "2027-01-01T00:00:00+00:00"
                }),
            ),
        ):
            res = probe_target_detailed({"id": 1, "url": "https://example.com/"})
            self.assertEqual(res["check"]["status_code"], 301)
            self.assertEqual(res["check"]["is_up"], 1)

        with (
            patch("websentinel.prober.validate_target_url", return_value=validated),
            patch(
                "websentinel.prober._connect_validated_ips",
                return_value=("93.184.216.34", FakeConn(FakeResp(302, {"Location": "https://example.com/next"})), 5.0, 8.0, {
                    "tls_protocol": "TLSv1.3", "tls_cipher": "AES", "tls_issuer": "CA",
                    "tls_days_remaining": 60, "tls_expires_at": "2027-01-01T00:00:00+00:00"
                }),
            ),
        ):
            res_loop = probe_target_detailed({"id": 1, "url": "https://example.com/"}, max_redirects=1)
            self.assertEqual(res_loop["check"]["is_up"], 0)
            self.assertEqual(res_loop["check"]["error_type"], "redirect_limit_exceeded")

    def test_external_empty_state_includes_source_status(self):
        ext = get_external_measurements(self.db_path, self.targets[0]["id"])
        self.assertEqual(ext["ripe_atlas"], [])
        self.assertEqual(ext["http_archive"], [])
        self.assertIn("ripe_atlas", ext["sources"])
        self.assertIn("http_archive", ext["sources"])

    def test_notification_smtp_status_and_failure_handling(self):
        with patch.dict(os.environ, {"WEBSENTINEL_SMTP_HOST": "", "WEBSENTINEL_SMTP_TO": ""}, clear=False):
            st = get_smtp_env_status()
            self.assertFalse(st["configured"])
            res = send_test_email()
            self.assertEqual(res["delivery_status"], "failed")
            self.assertIn("required", res["last_error"])

        with patch.dict(
            os.environ,
            {
                "WEBSENTINEL_SMTP_HOST": "smtp.invalid.local",
                "WEBSENTINEL_SMTP_TO": "ops@example.com",
                "WEBSENTINEL_SMTP_PASSWORD": "super-secret-password",
            },
            clear=False,
        ):
            resp = self.client.get("/api/v2/notifications")
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertTrue(body["smtp_status"]["configured"])
            self.assertTrue(body["smtp_status"]["smtp_password_configured"])
            self.assertNotIn("super-secret-password", resp.text)
            self.assertIn("rules", body)
            self.assertIn("history", body)

    def test_nab_benchmark_has_series_and_holdout_predictions(self):
        bm = get_external_benchmark_status()
        self.assertEqual(bm["status"], "trained")
        self.assertTrue(len(bm.get("series_preview", [])) > 0)
        self.assertTrue(len(bm.get("holdout_predictions", [])) > 0)

    def test_scheduler_start_and_healthz_reporting(self):
        sched = SweepScheduler(self.db_path, tick_sec=60)
        self.assertFalse(sched.is_running)
        with patch.object(sched, "run_sweep", return_value=True):
            sched.start()
            self.assertTrue(sched.is_scheduler_active)
            self.assertTrue(sched.is_running)
            st = sched.get_status()
            self.assertTrue(st["scheduler_active"])
            sched.stop()
        self.assertFalse(sched.is_scheduler_active)

        app_live = create_app(self.settings, start_scheduler=True)
        with patch("websentinel.scheduler.SweepScheduler.run_sweep", return_value=True):
            with TestClient(app_live) as live_client:
                h = live_client.get("/healthz").json()
                self.assertTrue(h["running"])
                self.assertTrue(h["scheduler"]["scheduler_active"])
                self.assertGreater(h["registered_jobs"], 0)
