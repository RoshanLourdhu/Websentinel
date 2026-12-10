import csv
import io
import socket
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from websentinel.config import DEFAULT_SITES, ROOT_DIR, Settings
from websentinel.migrations import init_db
from websentinel.prober import probe_target
from websentinel.security import ValidatedTarget
from websentinel.server import create_app
from websentinel.storage import get_snapshot, get_targets, insert_checks


class WebSentinelTestCase(unittest.TestCase):
    """Regression tests preserving WebSentinel 1.0 probing, snapshot, and HTTP behavior."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.test_db_path = Path(self.tmpdir.name) / "test_sentinel.db"
        init_db(self.test_db_path)
        self.target = get_targets(self.test_db_path)[0]

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_probe_success_and_tls_days(self):
        """probe_target() records HTTP 200 as is_up=1 and computes positive TLS days remaining."""
        validated = ValidatedTarget(
            url="https://example.com/",
            scheme="https",
            hostname="example.com",
            port=443,
            resolved_ips=("93.184.216.34",),
        )
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.getheaders.return_value = [("Content-Type", "text/html")]
        mock_resp.read.return_value = b"<html>ok</html>"

        mock_conn = MagicMock()
        mock_conn.getresponse.return_value = mock_resp
        tls_info = {
            "tls_protocol": "TLSv1.3",
            "tls_cipher": "TLS_AES_256_GCM_SHA384",
            "tls_issuer": "DigiCert",
            "tls_days_remaining": 45,
            "tls_expires_at": "2027-01-24T00:00:00+00:00",
        }

        with patch("websentinel.prober.validate_target_url", return_value=validated), patch(
            "websentinel.prober._open_pinned_connection",
            return_value=(mock_conn, 12.5, 24.0, tls_info),
        ):
            result = probe_target({"id": 1, "url": "https://example.com"})

        self.assertEqual(result["status_code"], 200)
        self.assertGreaterEqual(result["total_ms"], 0.0)
        self.assertEqual(result["is_up"], 1)
        self.assertEqual(result["error_message"], "")
        self.assertEqual(result["tls_days_remaining"], 45)
        self.assertEqual(result["tls_protocol"], "TLSv1.3")
        self.assertEqual(result["tls_issuer"], "DigiCert")
        self.assertEqual(result["resolved_ip"], "93.184.216.34")

    def test_probe_http_error(self):
        """probe_target() records HTTP 5xx errors as is_up=0 with status code and error text."""
        validated = ValidatedTarget(
            url="https://example.com/",
            scheme="https",
            hostname="example.com",
            port=443,
            resolved_ips=("93.184.216.34",),
        )
        mock_resp = MagicMock()
        mock_resp.status = 503
        mock_resp.getheaders.return_value = []
        mock_resp.read.return_value = b"Service Unavailable"

        mock_conn = MagicMock()
        mock_conn.getresponse.return_value = mock_resp
        tls_info = {
            "tls_protocol": "TLSv1.3",
            "tls_cipher": None,
            "tls_issuer": None,
            "tls_days_remaining": None,
            "tls_expires_at": None,
        }

        with patch("websentinel.prober.validate_target_url", return_value=validated), patch(
            "websentinel.prober._open_pinned_connection",
            return_value=(mock_conn, 10.0, 20.0, tls_info),
        ):
            result = probe_target({"id": 1, "url": "https://example.com"})

        self.assertEqual(result["status_code"], 503)
        self.assertEqual(result["is_up"], 0)
        self.assertEqual(result["error_type"], "http_5xx")
        self.assertIn("503", result["error_message"])
        self.assertIsNone(result["tls_days_remaining"])

    def test_probe_network_failure(self):
        """probe_target() records connection failures with status_code=0, is_up=0, and NULL timings."""
        validated = ValidatedTarget(
            url="https://example.com/",
            scheme="https",
            hostname="example.com",
            port=443,
            resolved_ips=("93.184.216.34",),
        )
        with patch("websentinel.prober.validate_target_url", return_value=validated), patch(
            "websentinel.prober._open_pinned_connection",
            side_effect=TimeoutError("timed out"),
        ):
            result = probe_target({"id": 1, "url": "https://example.com"})

        self.assertEqual(result["status_code"], 0)
        self.assertEqual(result["is_up"], 0)
        self.assertEqual(result["error_type"], "timeout")
        self.assertIn("timed out", result["error_message"])
        self.assertIsNone(result["total_ms"])
        self.assertIsNone(result["tls_days_remaining"])

    def test_snapshot_metrics_and_incident_starts(self):
        """get_snapshot() aggregates uptime, latency, hours, and only incident starts."""
        rows = [
            {
                "target_id": self.target["id"],
                "sweep_id": "s1",
                "is_retry": 0,
                "checked_at": "2026-12-08T10:00:00+00:00",
                "status_code": 200,
                "is_up": 1,
                "total_ms": 100.0,
                "tls_days_remaining": 60,
                "error_type": None,
                "error_message": "",
            },
            {
                "target_id": self.target["id"],
                "sweep_id": "s2",
                "is_retry": 0,
                "checked_at": "2026-12-08T10:05:00+00:00",
                "status_code": 500,
                "is_up": 0,
                "total_ms": 250.0,
                "tls_days_remaining": 60,
                "error_type": "http_5xx",
                "error_message": "HTTP 500",
            },
            {
                "target_id": self.target["id"],
                "sweep_id": "s3",
                "is_retry": 0,
                "checked_at": "2026-12-08T10:10:00+00:00",
                "status_code": 500,
                "is_up": 0,
                "total_ms": 300.0,
                "tls_days_remaining": 60,
                "error_type": "http_5xx",
                "error_message": "HTTP 500",
            },
            {
                "target_id": self.target["id"],
                "sweep_id": "s4",
                "is_retry": 0,
                "checked_at": "2026-12-08T11:00:00+00:00",
                "status_code": 200,
                "is_up": 1,
                "total_ms": 200.0,
                "tls_days_remaining": 60,
                "error_type": None,
                "error_message": "",
            },
        ]
        insert_checks(self.test_db_path, rows)

        snap = get_snapshot(self.test_db_path, running=False)
        site_entry = next(s for s in snap["sites"] if s["site"] == DEFAULT_SITES[0])
        self.assertEqual(site_entry["samples"], 4)
        self.assertEqual(site_entry["uptime"], 50.0)
        self.assertEqual(site_entry["avg_ms"], 150.0)
        self.assertEqual(site_entry["failures"], 2)
        self.assertEqual(len(snap["incidents"]), 1)
        self.assertEqual(snap["incidents"][0]["ts"], "2026-12-08T10:05:00+00:00")
        self.assertEqual([h["hour"] for h in snap["hours"]], ["10", "11"])

    def test_http_endpoints(self):
        """FastAPI app serves dashboard, JSON API, CSV export, POST /check, and 404."""
        insert_checks(
            self.test_db_path,
            [
                {
                    "target_id": self.target["id"],
                    "sweep_id": "s1",
                    "is_retry": 0,
                    "checked_at": "2026-12-08T12:00:00+00:00",
                    "status_code": 200,
                    "is_up": 1,
                    "total_ms": 85.5,
                    "tls_days_remaining": 90,
                    "error_type": None,
                    "error_message": "",
                }
            ],
        )

        settings = Settings(
            db_path=self.test_db_path,
            index_path=ROOT_DIR / "index.html",
            open_browser=False,
        )
        app = create_app(settings, start_scheduler=False)
        with TestClient(app) as client:
            resp = client.get("/")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("WEBSENTINEL", resp.text)

            api_resp = client.get("/api")
            self.assertEqual(api_resp.status_code, 200)
            payload = api_resp.json()
            self.assertIn("sites", payload)
            self.assertIn("hours", payload)
            self.assertIn("incidents", payload)
            self.assertIn("running", payload)

            csv_resp = client.get("/report.csv")
            self.assertEqual(csv_resp.status_code, 200)
            parsed = list(csv.reader(io.StringIO(csv_resp.text)))
            self.assertEqual(
                parsed[0],
                ["site", "UTC timestamp", "HTTP code", "response ms", "success", "error", "TLS days"],
            )
            self.assertEqual(len(parsed), 2)

            with patch.object(app.state.scheduler, "trigger_sweep") as mock_trigger:
                post_resp = client.post("/check")
                self.assertEqual(post_resp.status_code, 200)
                self.assertEqual(post_resp.json(), {})
                mock_trigger.assert_called_once()

            missing = client.get("/does-not-exist")
            self.assertEqual(missing.status_code, 404)


if __name__ == "__main__":
    unittest.main()
