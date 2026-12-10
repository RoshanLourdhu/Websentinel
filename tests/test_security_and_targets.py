import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from websentinel.config import ROOT_DIR, Settings
from websentinel.security import UnsafeTargetError, safe_fetch, validate_target_url
from websentinel.server import create_app


def _public_addr_info(*_args, **_kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]


class SecurityValidationTestCase(unittest.TestCase):
    """Unit tests for URL validation, SSRF protection, DNS checks, and redirect safety."""

    def test_blocks_unsupported_schemes_and_credentials(self):
        bad_urls = [
            "",
            "   ",
            "file:///etc/passwd",
            "ftp://example.com/resource",
            "gopher://127.0.0.1:70/",
            "javascript:alert(1)",
            "https://user:pass@example.com/",
            "https://example.com/\nheader",
        ]
        for url in bad_urls:
            with self.subTest(url=url):
                with self.assertRaises(UnsafeTargetError):
                    validate_target_url(url, resolve_dns=False)

    def test_blocks_localhost_private_metadata_and_mapped_ips(self):
        blocked = [
            "http://localhost/admin",
            "http://api.localhost/",
            "http://printer.local/",
            "http://127.0.0.1/",
            "http://[::1]/",
            "http://0.0.0.0/",
            "http://10.0.0.5/",
            "http://172.16.0.10/",
            "http://192.168.1.1/",
            "http://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/computeMetadata/v1/",
            "http://[::ffff:127.0.0.1]/",
        ]
        for url in blocked:
            with self.subTest(url=url):
                with self.assertRaises(UnsafeTargetError):
                    validate_target_url(url, resolve_dns=True)

    def test_blocks_dangerous_ports(self):
        for url in (
            "http://example.com:22/",
            "https://example.com:3306/",
            "http://example.com:6379/",
        ):
            with self.subTest(url=url):
                with self.assertRaises(UnsafeTargetError):
                    validate_target_url(url, resolve_dns=False)

    def test_blocks_dns_resolving_to_private_ip_or_failing(self):
        private_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.10.10.10", 443))]
        with patch("socket.getaddrinfo", return_value=private_dns):
            with self.assertRaises(UnsafeTargetError):
                validate_target_url("https://rebind.example.com/", resolve_dns=True)

        with patch("socket.getaddrinfo", side_effect=socket.gaierror("NXDOMAIN")):
            with self.assertRaises(UnsafeTargetError):
                validate_target_url("https://nonexistent.example.invalid/", resolve_dns=True)

    def test_safe_fetch_blocks_redirect_to_metadata_and_excess_hops(self):
        redirect_resp = MagicMock()
        redirect_resp.status = 302
        redirect_resp.getheader.return_value = "http://169.254.169.254/latest/meta-data/"
        redirect_resp.read.return_value = b""

        mock_conn = MagicMock()
        mock_conn.getresponse.return_value = redirect_resp

        with patch("socket.getaddrinfo", side_effect=_public_addr_info), patch(
            "websentinel.security._PinnedHTTPSConnection", return_value=mock_conn
        ):
            with self.assertRaises(UnsafeTargetError):
                safe_fetch("https://example.com/start")

        # Exceeding max_redirects
        loop_resp = MagicMock()
        loop_resp.status = 302
        loop_resp.getheader.return_value = "https://example.com/next"
        loop_resp.read.return_value = b""
        mock_loop_conn = MagicMock()
        mock_loop_conn.getresponse.return_value = loop_resp

        with patch("socket.getaddrinfo", side_effect=_public_addr_info), patch(
            "websentinel.security._PinnedHTTPSConnection", return_value=mock_loop_conn
        ):
            with self.assertRaises(UnsafeTargetError):
                safe_fetch("https://example.com/start", max_redirects=2)


class TargetCrudApiTestCase(unittest.TestCase):
    """Integration tests for Website Management CRUD endpoints."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "crud_test.db"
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

    def test_create_get_update_pause_resume_and_delete_target(self):
        with patch("socket.getaddrinfo", side_effect=_public_addr_info):
            create_resp = self.client.post(
                "/api/v2/targets",
                json={
                    "url": "https://example.com",
                    "name": "Example Site",
                    "interval_sec": 120,
                    "latency_warn_ms": 750,
                },
            )
            self.assertEqual(create_resp.status_code, 201)
            target = create_resp.json()["target"]
            tid = target["id"]
            self.assertEqual(target["name"], "Example Site")
            self.assertEqual(target["interval_sec"], 120)
            self.assertEqual(target["latency_warn_ms"], 750)
            self.assertEqual(target["enabled"], 1)

            # Duplicate URL -> 409
            dup_resp = self.client.post("/api/v2/targets", json={"url": "https://example.com"})
            self.assertEqual(dup_resp.status_code, 409)

        # Search filter
        search_resp = self.client.get("/api/v2/targets?search=example.com")
        self.assertEqual(search_resp.status_code, 200)
        self.assertEqual(len(search_resp.json()["targets"]), 1)

        # Get single target
        get_resp = self.client.get(f"/api/v2/targets/{tid}")
        self.assertEqual(get_resp.status_code, 200)
        self.assertEqual(get_resp.json()["target"]["id"], tid)

        # Pause monitoring + update threshold
        pause_resp = self.client.patch(
            f"/api/v2/targets/{tid}",
            json={"enabled": False, "latency_warn_ms": 1500, "interval_sec": 180},
        )
        self.assertEqual(pause_resp.status_code, 200)
        updated = pause_resp.json()["target"]
        self.assertEqual(updated["enabled"], 0)
        self.assertEqual(updated["latency_warn_ms"], 1500)
        self.assertEqual(updated["interval_sec"], 180)

        # Resume monitoring
        resume_resp = self.client.patch(f"/api/v2/targets/{tid}", json={"enabled": True})
        self.assertEqual(resume_resp.status_code, 200)
        self.assertEqual(resume_resp.json()["target"]["enabled"], 1)

        # Reject SSRF URL on POST and PATCH
        bad_post = self.client.post("/api/v2/targets", json={"url": "http://127.0.0.1:80/"})
        self.assertEqual(bad_post.status_code, 400)

        bad_patch = self.client.patch(
            f"/api/v2/targets/{tid}", json={"url": "http://169.254.169.254/latest"}
        )
        self.assertEqual(bad_patch.status_code, 400)

        # Reject invalid interval (< 60s) -> 422
        bad_interval = self.client.patch(f"/api/v2/targets/{tid}", json={"interval_sec": 10})
        self.assertEqual(bad_interval.status_code, 422)

        # Delete target
        del_resp = self.client.delete(f"/api/v2/targets/{tid}")
        self.assertEqual(del_resp.status_code, 200)
        self.assertTrue(del_resp.json()["deleted"])

        missing_resp = self.client.get(f"/api/v2/targets/{tid}")
        self.assertEqual(missing_resp.status_code, 404)


if __name__ == "__main__":
    unittest.main()
