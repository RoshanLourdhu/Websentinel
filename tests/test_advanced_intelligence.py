from datetime import datetime, timedelta, timezone
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from websentinel.assistant import ask_assistant
from websentinel.config import ROOT_DIR, Settings
from websentinel.dataset import get_dataset_quality_and_readiness
from websentinel.external import sync_http_archive_baseline, sync_ripe_atlas
from websentinel.ml import forecast_target_latency, predict_anomalies, train_isolation_forest
from websentinel.server import create_app
from websentinel.storage import get_targets, insert_checks


class AdvancedIntelligenceTestCase(unittest.TestCase):
    """Tests for Dataset Quality, External APIs, Isolation Forest, Forecasting, and Ollama Assistant."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "adv_test.db"
        self.model_dir = Path(self.tmpdir.name) / "models"
        self.settings = Settings(db_path=self.db_path, index_path=ROOT_DIR / "index.html", open_browser=False)
        self.app = create_app(self.settings, start_scheduler=False)
        self.client_cm = TestClient(self.app)
        self.client = self.client_cm.__enter__()
        self.target = get_targets(self.db_path)[0]

    def tearDown(self):
        self.client_cm.__exit__(None, None, None)
        self.tmpdir.cleanup()

    def _seed_15_days(self, count: int = 360):
        start = datetime(2026, 11, 20, 0, 0, tzinfo=timezone.utc)
        rows = []
        for i in range(count):
            dt = start + timedelta(hours=i)
            is_spike = i == count - 5
            rows.append(
                {
                    "target_id": self.target["id"],
                    "sweep_id": f"s{i}",
                    "is_retry": 0,
                    "checked_at": dt.isoformat(),
                    "status_code": 200,
                    "is_up": 1,
                    "resolved_ip": "93.184.216.34",
                    "dns_ms": 8.0,
                    "tcp_ms": 15.0,
                    "tls_ms": 20.0,
                    "ttfb_ms": 40.0 + (400.0 if is_spike else 5.0 * math.sin(i / 4.0)),
                    "total_ms": 95.0 + (800.0 if is_spike else 10.0 * math.sin(i / 4.0)),
                    "redirect_count": 0,
                    "response_bytes": 2048,
                    "tls_days_remaining": 60,
                    "tls_protocol": "TLSv1.3",
                    "tls_cipher": "TLS_AES_256_GCM_SHA384",
                    "tls_issuer": "DigiCert",
                    "error_type": None,
                    "error_message": "",
                }
            )
        insert_checks(self.db_path, rows)

    def test_dataset_readiness_gates_insufficient_data(self):
        insert_checks(
            self.db_path,
            [
                {
                    "target_id": self.target["id"],
                    "sweep_id": "s1",
                    "is_retry": 0,
                    "checked_at": "2026-12-10T01:00:00+00:00",
                    "status_code": 0,
                    "is_up": 0,
                    "total_ms": None,
                    "error_type": "timeout",
                    "error_message": "timed out",
                }
            ],
        )
        q = get_dataset_quality_and_readiness(self.db_path)
        self.assertEqual(q["total_records"], 1)
        self.assertEqual(q["missing_value_counts"]["total_ms"], 1)
        self.assertFalse(q["model_readiness"]["isolation_forest"]["ready"])

        res = train_isolation_forest(self.db_path, model_dir=self.model_dir)
        self.assertEqual(res["status"], "insufficient_data")

        fc = forecast_target_latency(self.db_path, self.target["id"])
        self.assertEqual(fc["status"], "insufficient_data")

    def test_isolation_forest_and_forecasting_on_sufficient_data(self):
        self._seed_15_days(count=360)

        train_res = train_isolation_forest(self.db_path, model_dir=self.model_dir)
        self.assertEqual(train_res["status"], "trained")
        self.assertTrue(Path(train_res["model_path"]).exists())
        self.assertIn("holdout_anomaly_rate_pct", train_res["evaluation"])

        pred_res = predict_anomalies(self.db_path, model_dir=self.model_dir, limit=20)
        self.assertEqual(pred_res["status"], "ok")
        self.assertEqual(len(pred_res["predictions"]), 20)

        fc_res = forecast_target_latency(self.db_path, self.target["id"], horizon_steps=4)
        self.assertEqual(fc_res["status"], "ok")
        self.assertEqual(len(fc_res["forecast"]), 4)
        self.assertIn("mae_ms", fc_res["evaluation"])
        self.assertIn("baseline_mae_ms", fc_res["evaluation"])

    def test_external_api_graceful_failure(self):
        with patch("websentinel.external.httpx.Client", side_effect=RuntimeError("offline")):
            ripe = sync_ripe_atlas(self.db_path, self.target["id"])
        self.assertFalse(ripe["available"])
        self.assertEqual(ripe["ingested"], 0)

        har = sync_http_archive_baseline(self.db_path, self.target["id"])
        self.assertFalse(har["available"])

    def test_ollama_unavailable_fallback_and_query_validation(self):
        with self.assertRaises(ValueError):
            ask_assistant(self.db_path, "   ")

        bad_http = self.client.post("/api/v2/assistant/query", json={"question": ""})
        self.assertEqual(bad_http.status_code, 422)

        with patch("websentinel.assistant.httpx.Client", side_effect=RuntimeError("no ollama")):
            ans = ask_assistant(self.db_path, "Summarize monitoring status")
        self.assertFalse(ans["ollama_reachable"])
        self.assertEqual(ans["mode"], "deterministic_fallback")
        self.assertIn("Fleet status", ans["observed_facts"])


if __name__ == "__main__":
    unittest.main()
