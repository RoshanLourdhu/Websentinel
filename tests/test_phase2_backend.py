import csv
import io
import socket
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from websentinel.config import ROOT_DIR, Settings
from websentinel.incidents import evaluate_incident_for_check, get_incident_metrics
from websentinel.prober import probe_target
from websentinel.scheduler import SweepScheduler
from websentinel.security import ValidatedTarget
from websentinel.server import create_app
from websentinel.storage import get_targets, insert_checks, update_target


def _make_mock_detail(status=200, total_ms=110.0, tls_days=60, headers=None, is_up=1, error_type=None, error_msg=""):
    return {
        "check": {
            "target_id": 1,
            "sweep_id": "assessment",
            "is_retry": 0,
            "checked_at": "2026-12-10T08:00:00+00:00",
            "status_code": status,
            "is_up": is_up,
            "resolved_ip": "93.184.216.34",
            "dns_ms": 8.0,
            "tcp_ms": 15.0,
            "tls_ms": 22.0,
            "ttfb_ms": 45.0,
            "total_ms": total_ms if is_up else None,
            "redirect_count": 0,
            "response_bytes": 1024,
            "tls_days_remaining": tls_days,
            "tls_protocol": "TLSv1.3",
            "tls_cipher": "TLS_AES_256_GCM_SHA384",
            "tls_issuer": "DigiCert",
            "error_type": error_type,
            "error_message": error_msg,
        },
        "headers": headers or {"Content-Type": "text/html", "Strict-Transport-Security": "max-age=31536000"},
        "redirect_chain": [],
        "final_url": "https://www.python.org",
        "tls_expires_at": "2027-02-01T00:00:00+00:00",
    }


class Phase2BackendTestCase(unittest.TestCase):
    """Comprehensive tests for Stage 2 prober/scheduler, Stage 3 assessment, Stage 4 incidents, and Stage 5 APIs."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "phase2_test.db"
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

    def test_prober_dns_tcp_tls_failures_store_null_timings(self):
        with patch("websentinel.prober.validate_target_url", side_effect=OSError("dns fail")):
            dns_fail = probe_target({"id": 1, "url": "https://example.com"})
        self.assertEqual(dns_fail["is_up"], 0)
        self.assertIsNone(dns_fail["dns_ms"])
        self.assertIsNone(dns_fail["total_ms"])

        validated = ValidatedTarget("https://example.com/", "https", "example.com", 443, ("93.184.216.34",))
        with patch("websentinel.prober.validate_target_url", return_value=validated), patch(
            "websentinel.prober._open_pinned_connection", side_effect=ssl.SSLError("bad cert")
        ):
            tls_fail = probe_target({"id": 1, "url": "https://example.com"})
        self.assertEqual(tls_fail["error_type"], "tls_error")
        self.assertIsNone(tls_fail["total_ms"])

    def test_scheduler_skips_paused_targets(self):
        # Pause all except target 0
        for t in self.targets[1:]:
            update_target(self.db_path, t["id"], {"enabled": False})

        sched = SweepScheduler(self.db_path)
        with patch("websentinel.scheduler.probe_target", return_value=_make_mock_detail()["check"]) as mock_probe:
            ran = sched.run_sweep(force=True)
        self.assertTrue(ran)
        self.assertEqual(mock_probe.call_count, 1)

    def test_initial_assessment_endpoints_and_storage(self):
        tid = self.targets[0]["id"]
        with patch("websentinel.assessor.probe_target_detailed", return_value=_make_mock_detail()), patch(
            "websentinel.assessor._lookup_dns_a_aaaa", return_value=(["151.101.1.223"], ["2a04:4e42::223"])
        ):
            post_resp = self.client.post(f"/api/v2/targets/{tid}/assess")
        self.assertEqual(post_resp.status_code, 200)
        assess = post_resp.json()["assessment"]
        self.assertEqual(assess["website"]["resolved_ip"], "93.184.216.34")
        self.assertEqual(assess["security"]["security_score"], 20)
        self.assertEqual(len(assess["security"]["observations"]), 5)

        get_resp = self.client.get(f"/api/v2/targets/{tid}/assessment")
        self.assertEqual(get_resp.status_code, 200)
        self.assertEqual(get_resp.json()["assessment"]["target_id"], tid)

    def test_incident_lifecycle_no_duplicates_and_mttr_mtbf(self):
        t = self.targets[0]
        # retry_count = 1 -> threshold = 2 consecutive failures
        f1 = {**_make_mock_detail(status=503, is_up=0, error_type="http_5xx", error_msg="HTTP 503")["check"], "target_id": t["id"], "checked_at": "2026-12-10T01:00:00+00:00"}
        f2 = {**f1, "checked_at": "2026-12-10T01:05:00+00:00"}
        f3 = {**f1, "checked_at": "2026-12-10T01:10:00+00:00"}
        ok1 = {**_make_mock_detail(status=200, is_up=1)["check"], "target_id": t["id"], "checked_at": "2026-12-10T01:15:00+00:00"}

        ids = insert_checks(self.db_path, [f1])
        self.assertIsNone(evaluate_incident_for_check(self.db_path, t, f1, ids[0]))

        ids2 = insert_checks(self.db_path, [f2])
        inc1 = evaluate_incident_for_check(self.db_path, t, f2, ids2[0])
        self.assertIsNotNone(inc1)
        self.assertEqual(inc1["status"], "open")

        # Ongoing failure must NOT create duplicate incident
        ids3 = insert_checks(self.db_path, [f3])
        self.assertIsNone(evaluate_incident_for_check(self.db_path, t, f3, ids3[0]))

        # Acknowledge via API
        ack = self.client.patch(f"/api/v2/incidents/{inc1['id']}", json={"status": "acknowledged"})
        self.assertEqual(ack.status_code, 200)
        self.assertEqual(ack.json()["incident"]["status"], "acknowledged")

        # Recovery check resolves incident & computes duration (10 min = 600s)
        ids_ok = insert_checks(self.db_path, [ok1])
        resolved = evaluate_incident_for_check(self.db_path, t, ok1, ids_ok[0])
        self.assertEqual(resolved["status"], "resolved")
        self.assertEqual(resolved["duration_sec"], 600)

        metrics = get_incident_metrics(self.db_path, target_id=t["id"])
        self.assertEqual(metrics["mttr_sec"], 600.0)
        self.assertIsNone(metrics["mtbf_sec"])  # Only 1 incident -> MTBF must be None

    def test_performance_network_security_dashboard_and_reports_apis(self):
        tid = self.targets[0]["id"]
        c1 = {**_make_mock_detail(total_ms=100.0, tls_days=20)["check"], "target_id": tid, "checked_at": "2026-12-10T07:00:00+00:00"}
        c2 = {**_make_mock_detail(total_ms=200.0, tls_days=20)["check"], "target_id": tid, "checked_at": "2026-12-10T07:05:00+00:00"}
        c3 = {**_make_mock_detail(status=500, is_up=0, tls_days=20, error_type="http_5xx", error_msg="=BAD")["check"], "target_id": tid, "checked_at": "2026-12-10T07:10:00+00:00"}
        insert_checks(self.db_path, [c1, c2, c3])

        dash = self.client.get("/api/v2/dashboard?range=all")
        self.assertEqual(dash.status_code, 200)
        djson = dash.json()
        self.assertEqual(djson["total_websites"], 12)
        self.assertEqual(len(djson["ssl_warnings"]), 1)

        perf = self.client.get(f"/api/v2/targets/{tid}/performance?range=all")
        self.assertEqual(perf.status_code, 200)
        pjson = perf.json()
        self.assertEqual(pjson["avg_ms"], 150.0)
        self.assertEqual(pjson["min_ms"], 100.0)
        self.assertEqual(pjson["max_ms"], 200.0)
        self.assertAlmostEqual(pjson["uptime_pct"], 66.67, places=1)

        net = self.client.get(f"/api/v2/targets/{tid}/network?range=all")
        self.assertEqual(net.status_code, 200)
        self.assertEqual(net.json()["latest"]["resolved_ip"], "93.184.216.34")
        self.assertEqual(len(net.json()["network_error_history"]), 1)

        sec = self.client.get(f"/api/v2/targets/{tid}/security")
        self.assertEqual(sec.status_code, 200)
        self.assertTrue(sec.json()["expiring_soon"])

        details = self.client.get(f"/api/v2/targets/{tid}/details?range=all")
        self.assertEqual(details.status_code, 200)
        self.assertIn("performance", details.json())

        rep = self.client.get(f"/api/v2/reports/summary?target_id={tid}")
        self.assertEqual(rep.status_code, 200)
        self.assertEqual(len(rep.json()["summary"]), 1)

        csv_resp = self.client.get(f"/api/v2/reports/export.csv?target_id={tid}")
        self.assertEqual(csv_resp.status_code, 200)
        rows = list(csv.reader(io.StringIO(csv_resp.text)))
        self.assertEqual(len(rows), 4)
        self.assertTrue(rows[3][13].startswith("'="))


if __name__ == "__main__":
    unittest.main()
