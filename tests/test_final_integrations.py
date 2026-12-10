import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
import zipfile

from fastapi.testclient import TestClient
import httpx

from websentinel.assistant import ask_assistant, get_assistant_status, set_app_setting, test_ollama_connection
from websentinel.config import ROOT_DIR, Settings
from websentinel.external import (
    get_external_measurements,
    list_tranco_catalog,
    sync_crux,
    sync_http_archive_baseline,
    sync_ripe_atlas,
    sync_tranco_top_sites,
)
from websentinel.server import create_app
from websentinel.storage import get_targets


class OllamaAndExternalDatasetsTestCase(unittest.TestCase):
    """Comprehensive tests for Ollama discovery/inference/fallback and CrUX/HAR/RIPE/Tranco."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "final_test.db"
        self.settings = Settings(db_path=self.db_path, index_path=ROOT_DIR / "index.html", open_browser=False)
        self.app = create_app(self.settings, start_scheduler=False)
        self.client_cm = TestClient(self.app)
        self.client = self.client_cm.__enter__()
        self.target = get_targets(self.db_path)[0]

    def tearDown(self):
        self.client_cm.__exit__(None, None, None)
        self.tmpdir.cleanup()

    def test_ollama_no_models_and_missing_model(self):
        with patch("websentinel.assistant.discover_ollama_models", return_value={"server_reachable": True, "models": [], "error": None}):
            st = get_assistant_status(self.db_path)
            self.assertTrue(st["server_reachable"])
            self.assertFalse(st["selected_model_installed"])
            self.assertIn("No Ollama models installed", st["setup_instruction"])

        set_app_setting(self.db_path, "ollama_model", "nonexistent:latest")
        with patch(
            "websentinel.assistant.discover_ollama_models",
            return_value={"server_reachable": True, "models": [{"name": "llama3:latest"}], "error": None},
        ):
            st2 = get_assistant_status(self.db_path)
            self.assertFalse(st2["selected_model_installed"])
            test_res = test_ollama_connection(self.db_path)
            self.assertFalse(test_res["ok"])

    def test_ollama_successful_inference_timeout_and_invalid_response(self):
        set_app_setting(self.db_path, "ollama_model", "llama3:latest")
        disc = {"server_reachable": True, "models": [{"name": "llama3:latest"}], "error": None}

        # Successful /api/chat inference
        with patch("websentinel.assistant.discover_ollama_models", return_value=disc), patch(
            "websentinel.assistant._call_ollama_chat", return_value=("Observed 12 sites.", 120.5)
        ):
            res = ask_assistant(self.db_path, "Summarize monitoring")
            self.assertEqual(res["mode"], "ollama")
            self.assertEqual(res["model"], "llama3:latest")
            self.assertEqual(res["ai_interpretation"], "Observed 12 sites.")

            test_ok = test_ollama_connection(self.db_path)
            self.assertTrue(test_ok["ok"])

        # Timeout fallback + error recorded
        with patch("websentinel.assistant.discover_ollama_models", return_value=disc), patch(
            "websentinel.assistant._call_ollama_chat", side_effect=httpx.ReadTimeout("timed out")
        ):
            res_to = ask_assistant(self.db_path, "Summarize monitoring")
            self.assertEqual(res_to["mode"], "deterministic_fallback")
            self.assertIn("ReadTimeout", res_to["inference_error"])
            st = get_assistant_status(self.db_path)
            self.assertFalse(st["last_inference_ok"])

        # Invalid empty response from Ollama
        with patch("websentinel.assistant.discover_ollama_models", return_value=disc), patch(
            "websentinel.assistant._call_ollama_chat", side_effect=RuntimeError("empty message")
        ):
            res_bad = ask_assistant(self.db_path, "Summarize monitoring")
            self.assertEqual(res_bad["mode"], "deterministic_fallback")

    def test_settings_api_updates_model(self):
        with patch(
            "websentinel.assistant.discover_ollama_models",
            return_value={"server_reachable": True, "models": [{"name": "llama3:latest"}], "error": None},
        ):
            resp = self.client.patch(
                "/api/v2/settings",
                json={"ollama_model": "llama3:latest", "ollama_timeout_sec": 150},
            )
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["settings"]["ollama_model"], "llama3:latest")
            self.assertEqual(resp.json()["settings"]["ollama_timeout_sec"], 150)

    def test_crux_success_and_missing_origin(self):
        # Missing API key
        with patch.dict(os.environ, {"WEBSENTINEL_CRUX_API_KEY": ""}):
            no_key = sync_crux(self.db_path, self.target["id"])
            self.assertFalse(no_key["available"])

        # Success response
        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.json.return_value = {
            "record": {
                "key": {"formFactor": "PHONE"},
                "metrics": {
                    "largest_contentful_paint": {"percentiles": {"p75": 1800}},
                    "interaction_to_next_paint": {"percentiles": {"p75": 120}},
                    "cumulative_layout_shift": {"percentiles": {"p75": 0.05}},
                    "first_contentful_paint": {"percentiles": {"p75": 900}},
                    "round_trip_time": {"percentiles": {"p75": 45}},
                },
                "collectionPeriod": {"firstDate": {"year": 2026, "month": 11, "day": 1}},
            }
        }
        mock_client = MagicMock()
        mock_client.__enter__.return_value.post.return_value = ok_resp

        with patch.dict(os.environ, {"WEBSENTINEL_CRUX_API_KEY": "test-key"}), patch(
            "websentinel.external.httpx.Client", return_value=mock_client
        ):
            res = sync_crux(self.db_path, self.target["id"])
            self.assertTrue(res["available"])
            self.assertEqual(res["ingested"], 1)
            self.assertEqual(res["data"]["lcp_p75_ms"], 1800.0)

        ext = get_external_measurements(self.db_path, self.target["id"])
        self.assertEqual(len(ext["crux"]), 1)

        # Missing origin (404)
        not_found = MagicMock()
        not_found.status_code = 404
        mock_client2 = MagicMock()
        mock_client2.__enter__.return_value.post.return_value = not_found
        with patch.dict(os.environ, {"WEBSENTINEL_CRUX_API_KEY": "test-key"}), patch(
            "websentinel.external.httpx.Client", return_value=mock_client2
        ):
            res404 = sync_crux(self.db_path, self.target["id"])
            self.assertTrue(res404["available"])
            self.assertEqual(res404["ingested"], 0)

    def test_ripe_atlas_success_and_tranco_import_does_not_auto_monitor(self):
        # RIPE Atlas success
        list_resp = MagicMock(status_code=200)
        list_resp.json.return_value = {"results": [{"id": 1001, "type": "ping"}]}
        res_resp = MagicMock(status_code=200)
        res_resp.json.return_value = [{"prb_id": 55, "country_code": "DE", "asn_v4": 3320, "result": [{"rtt": 22.5}]}]

        mock_client = MagicMock()
        mock_client.__enter__.return_value.get.side_effect = [list_resp, res_resp]
        with patch("websentinel.external.httpx.Client", return_value=mock_client):
            ripe = sync_ripe_atlas(self.db_path, self.target["id"])
        self.assertTrue(ripe["available"])
        self.assertEqual(ripe["ingested"], 1)

        # Tranco import (top 3 sample, targets count must stay 12!)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("top-1m.csv", "1,google.com\n2,youtube.com\n3,facebook.com\n")
        tr_resp = MagicMock(status_code=200, content=buf.getvalue())
        mock_tr_client = MagicMock()
        mock_tr_client.__enter__.return_value.get.return_value = tr_resp
        with patch("websentinel.external.httpx.Client", return_value=mock_tr_client):
            tr = sync_tranco_top_sites(self.db_path, limit=3)
        self.assertTrue(tr["available"])
        self.assertEqual(tr["ingested"], 3)
        self.assertEqual(len(list_tranco_catalog(self.db_path)), 3)
        self.assertEqual(len(get_targets(self.db_path)), 12)  # Not auto-monitored!


if __name__ == "__main__":
    unittest.main()
