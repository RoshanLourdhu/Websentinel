import csv
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from websentinel.config import ROOT_DIR, Settings
from websentinel.migrations import SCHEMA_VERSION
from websentinel.server import create_app
from websentinel.storage import get_targets, insert_checks


class ApiTestCase(unittest.TestCase):
    """Contract and compatibility tests for FastAPI endpoints."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "api_test.db"
        self.settings = Settings(
            db_path=self.db_path,
            index_path=ROOT_DIR / "index.html",
            open_browser=False,
        )
        self.app = create_app(self.settings, start_scheduler=False)
        self.client_cm = TestClient(self.app)
        self.client = self.client_cm.__enter__()

    def tearDown(self):
        self.client_cm.__exit__(None, None, None)
        self.tmpdir.cleanup()

    def test_dashboard_and_healthz(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("WEBSENTINEL", resp.text)

        for asset in ("/static/css/app.css", "/static/js/app.js", "/static/js/charts.js"):
            a_resp = self.client.get(asset)
            self.assertEqual(a_resp.status_code, 200)

        health = self.client.get("/healthz")
        self.assertEqual(health.status_code, 200)
        payload = health.json()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["db"], "ok")
        self.assertEqual(payload["schema_version"], SCHEMA_VERSION)

    def test_api_snapshot_check_and_csv_injection_neutralization(self):
        targets = get_targets(self.db_path)
        insert_checks(
            self.db_path,
            [
                {
                    "target_id": targets[0]["id"],
                    "sweep_id": "s1",
                    "is_retry": 0,
                    "checked_at": "2026-12-10T12:00:00+00:00",
                    "status_code": 500,
                    "is_up": 0,
                    "total_ms": 120.0,
                    "tls_days_remaining": 45,
                    "error_type": "http_5xx",
                    "error_message": "=cmd|' /C calc'!A0",
                }
            ],
        )

        api_resp = self.client.get("/api")
        self.assertEqual(api_resp.status_code, 200)
        data = api_resp.json()
        self.assertEqual(set(data.keys()), {"sites", "hours", "incidents", "running"})
        self.assertEqual(len(data["sites"]), 12)
        self.assertEqual(len(data["incidents"]), 1)

        csv_resp = self.client.get("/report.csv")
        self.assertEqual(csv_resp.status_code, 200)
        parsed = list(csv.reader(io.StringIO(csv_resp.text)))
        self.assertEqual(
            parsed[0],
            ["site", "UTC timestamp", "HTTP code", "response ms", "success", "error", "TLS days"],
        )
        self.assertTrue(parsed[1][5].startswith("'="))

        with patch.object(self.app.state.scheduler, "trigger_sweep") as mock_trigger:
            post_resp = self.client.post("/check")
            self.assertEqual(post_resp.status_code, 200)
            self.assertEqual(post_resp.json(), {})
            mock_trigger.assert_called_once()

    def test_v2_targets_and_404(self):
        resp = self.client.get("/api/v2/targets")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()["targets"]), 12)

        resp_enabled = self.client.get("/api/v2/targets?enabled=true")
        self.assertEqual(resp_enabled.status_code, 200)
        self.assertEqual(len(resp_enabled.json()["targets"]), 12)

        bad_param = self.client.get("/api/v2/targets?enabled=notabool")
        self.assertEqual(bad_param.status_code, 422)

        missing = self.client.get("/does-not-exist")
        self.assertEqual(missing.status_code, 404)


if __name__ == "__main__":
    unittest.main()
