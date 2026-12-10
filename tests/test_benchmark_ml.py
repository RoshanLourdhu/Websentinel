import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from websentinel.benchmark_ml import (
    BENCHMARK_MODEL_ID,
    get_external_benchmark_status,
    train_external_benchmark_model,
)
from websentinel.config import ROOT_DIR, Settings
from websentinel.server import create_app


class BenchmarkMLTestCase(unittest.TestCase):
    """Tests for the separate NAB External Benchmark ML pipeline and API."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "benchmark_test.db"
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

    def test_missing_dataset_and_not_trained_status(self):
        empty_dir = Path(self.tmpdir.name) / "empty_nab"
        empty_dir.mkdir(parents=True, exist_ok=True)
        res = train_external_benchmark_model(nab_dir=empty_dir, model_dir=empty_dir)
        self.assertEqual(res["status"], "dataset_missing")

        st = get_external_benchmark_status(model_dir=empty_dir)
        self.assertEqual(st["status"], "not_trained")
        self.assertEqual(st["model_id"], BENCHMARK_MODEL_ID)

    def test_train_and_status_with_chronological_split(self):
        out_dir = Path(self.tmpdir.name) / "models"
        res = train_external_benchmark_model(model_dir=out_dir)
        self.assertEqual(res["status"], "trained")
        self.assertEqual(res["model_id"], BENCHMARK_MODEL_ID)
        self.assertIn("benchmark demonstration model", res["label"])
        self.assertEqual(res["dataset"]["total_records"], 4032)
        self.assertEqual(res["split"]["strategy"], "chronological_70_30")
        self.assertEqual(res["split"]["train_samples"], 2822)
        self.assertEqual(res["split"]["holdout_samples"], 1210)
        cm = res["evaluation"]["confusion_matrix"]
        self.assertEqual(set(cm.keys()), {"tn", "fp", "fn", "tp"})
        self.assertEqual(cm["tn"] + cm["fp"] + cm["fn"] + cm["tp"], 1210)
        self.assertIn("precision", res["evaluation"])
        self.assertIn("recall", res["evaluation"])
        self.assertIn("f1", res["evaluation"])
        self.assertTrue((out_dir / "external_benchmark_nab.joblib").exists())
        self.assertTrue((out_dir / "external_benchmark_nab.json").exists())

        loaded = get_external_benchmark_status(model_dir=out_dir)
        self.assertEqual(loaded["model_version"], res["model_version"])

    def test_api_separates_websentinel_and_external_benchmark(self):
        resp_ws = self.client.get("/api/v2/ml/status")
        self.assertEqual(resp_ws.status_code, 200)
        ws_data = resp_ws.json()
        self.assertIn("dataset_summary", ws_data)

        resp_bm = self.client.get("/api/v2/ml/benchmark")
        self.assertEqual(resp_bm.status_code, 200)
        bm_data = resp_bm.json()
        self.assertEqual(bm_data["model_id"], BENCHMARK_MODEL_ID)
        self.assertEqual(bm_data["status"], "trained")
