import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from websentinel.config import ROOT_DIR, Settings
from websentinel.server import create_app


class CloudRunConfigTestCase(unittest.TestCase):
    """Tests for Cloud Run PORT/host binding and read-only public demo guard."""

    def test_settings_reads_cloud_run_port_and_preserves_local_defaults(self):
        with patch.dict(os.environ, {}, clear=True):
            local_cfg = Settings.from_env()
            self.assertEqual(local_cfg.host, "127.0.0.1")
            self.assertEqual(local_cfg.port, 8767)
            self.assertTrue(local_cfg.open_browser)
            self.assertFalse(local_cfg.read_only_demo)

        with patch.dict(os.environ, {"PORT": "8080", "K_SERVICE": "websentinel"}, clear=True):
            cloud_cfg = Settings.from_env()
            self.assertEqual(cloud_cfg.host, "0.0.0.0")
            self.assertEqual(cloud_cfg.port, 8080)
            self.assertFalse(cloud_cfg.open_browser)

        with patch.dict(os.environ, {"PORT": "10000", "RENDER": "true"}, clear=True):
            render_cfg = Settings.from_env()
            self.assertEqual(render_cfg.host, "0.0.0.0")
            self.assertEqual(render_cfg.port, 10000)
            self.assertFalse(render_cfg.open_browser)

    def test_read_only_demo_blocks_mutations_unless_admin_token_matches(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = Settings(
                db_path=Path(tmpdir) / "ro_demo.db",
                index_path=ROOT_DIR / "index.html",
                open_browser=False,
                read_only_demo=True,
                admin_token="secret-demo-token",
            )
            app = create_app(cfg, start_scheduler=False)
            with TestClient(app) as client:
                self.assertEqual(client.get("/healthz").status_code, 200)
                self.assertEqual(client.get("/api/v2/dashboard").status_code, 200)

                blocked = client.post("/api/v2/targets", json={"url": "https://example.org"})
                self.assertEqual(blocked.status_code, 403)
                self.assertEqual(client.patch("/api/v2/settings", json={"ollama_timeout_sec": 30}).status_code, 403)
                self.assertEqual(client.post("/api/v2/dataset/prune", json={"retain_days": 30}).status_code, 403)

                allowed = client.patch(
                    "/api/v2/settings",
                    json={"ollama_timeout_sec": 30},
                    headers={"X-Admin-Token": "secret-demo-token"},
                )
                self.assertEqual(allowed.status_code, 200)
