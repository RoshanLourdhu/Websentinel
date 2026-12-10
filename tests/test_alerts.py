import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from websentinel.alerts import create_notification_channel, evaluate_alerts_for_check, list_alerts
from websentinel.config import ROOT_DIR, Settings
from websentinel.server import create_app
from websentinel.storage import get_targets, insert_checks


class AlertsAndNotificationsTestCase(unittest.TestCase):
    """Tests for alert generation, deduplication, retries, webhook/email validation, and APIs."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "alerts_test.db"
        self.settings = Settings(db_path=self.db_path, index_path=ROOT_DIR / "index.html", open_browser=False)
        self.app = create_app(self.settings, start_scheduler=False)
        self.client_cm = TestClient(self.app)
        self.client = self.client_cm.__enter__()
        self.target = get_targets(self.db_path)[0]

    def tearDown(self):
        self.client_cm.__exit__(None, None, None)
        self.tmpdir.cleanup()

    def test_alert_generation_deduplication_and_ack_resolve(self):
        slow_check = {
            "target_id": self.target["id"],
            "sweep_id": "s1",
            "is_retry": 0,
            "checked_at": "2026-12-10T08:00:00+00:00",
            "status_code": 200,
            "is_up": 1,
            "total_ms": 1500.0,
            "tls_days_remaining": 20,
            "error_type": None,
            "error_message": "",
        }
        insert_checks(self.db_path, [slow_check])
        created = evaluate_alerts_for_check(self.db_path, self.target, slow_check, settings=self.settings)
        types = {a["alert_type"] for a in created}
        self.assertIn("latency_threshold", types)
        self.assertIn("ssl_expiring", types)

        # Second identical check must be deduplicated
        dup = evaluate_alerts_for_check(self.db_path, self.target, slow_check, settings=self.settings)
        self.assertEqual(dup, [])

        # Acknowledge & resolve via API
        aid = created[0]["id"]
        ack = self.client.patch(f"/api/v2/alerts/{aid}", json={"status": "acknowledged"})
        self.assertEqual(ack.status_code, 200)
        self.assertEqual(ack.json()["alert"]["status"], "acknowledged")

        res = self.client.patch(f"/api/v2/alerts/{aid}", json={"status": "resolved"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["alert"]["status"], "resolved")

    def test_webhook_retry_failure_and_email_validation(self):
        # Reject SSRF webhook URL
        bad_wh = self.client.post(
            "/api/v2/notifications",
            json={"name": "Bad", "channel_type": "webhook", "config": {"url": "http://127.0.0.1/hook"}},
        )
        self.assertEqual(bad_wh.status_code, 400)

        # Reject incomplete email config
        bad_em = self.client.post(
            "/api/v2/notifications",
            json={"name": "BadEmail", "channel_type": "email", "config": {"smtp_host": ""}},
        )
        self.assertEqual(bad_em.status_code, 400)

        # Valid webhook channel with failing delivery retries 3 times
        create_notification_channel(
            self.db_path,
            name="OpsHook",
            channel_type="webhook",
            config={"url": "https://hooks.example.com/notify"},
        )
        outage_check = {
            "target_id": self.target["id"],
            "sweep_id": "s2",
            "is_retry": 0,
            "checked_at": "2026-12-10T08:05:00+00:00",
            "status_code": 503,
            "is_up": 0,
            "total_ms": None,
            "tls_days_remaining": 60,
            "error_type": "http_5xx",
            "error_message": "HTTP 503",
        }
        with patch("websentinel.alerts._send_webhook", side_effect=RuntimeError("timeout")) as mock_wh:
            evaluate_alerts_for_check(
                self.db_path,
                self.target,
                outage_check,
                incident_event={"id": None, "status": "open", "summary": "Down"},
                settings=self.settings,
            )
            self.assertEqual(mock_wh.call_count, 3)

        alerts = list_alerts(self.db_path)
        self.assertEqual(alerts[0]["delivery_status"], "failed")
        self.assertEqual(alerts[0]["attempts"], 3)


if __name__ == "__main__":
    unittest.main()
