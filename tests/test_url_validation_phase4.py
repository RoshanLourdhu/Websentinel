import socket
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from websentinel.config import ROOT_DIR, Settings
from websentinel.security import UnsafeTargetError, normalize_target_url
from websentinel.server import create_app


def _public_addr_info(*_args, **_kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]


def _mock_probe(code=200, is_up=1, redirects=0, err_type=None, err_msg="", tls_days=60):
    return {
        "check": {
            "target_id": 0,
            "sweep_id": "verify",
            "is_retry": 0,
            "checked_at": "2026-12-10T10:00:00+00:00",
            "status_code": code,
            "is_up": is_up,
            "resolved_ip": "93.184.216.34",
            "dns_ms": 5.0,
            "tcp_ms": 12.0,
            "tls_ms": 18.0,
            "ttfb_ms": 30.0,
            "total_ms": 65.0 if is_up else None,
            "redirect_count": redirects,
            "response_bytes": 512,
            "tls_days_remaining": tls_days,
            "tls_protocol": "TLSv1.3",
            "tls_cipher": "TLS_AES_256_GCM_SHA384",
            "tls_issuer": "DigiCert",
            "error_type": err_type,
            "error_message": err_msg,
        },
        "headers": {},
        "redirect_chain": [],
        "final_url": "https://example.com",
        "tls_expires_at": None,
    }


class UrlNormalizationAndVerificationTestCase(unittest.TestCase):
    """Comprehensive tests for Phase 4 URL normalization, duplicate detection, and domain verification."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "phase4_test.db"
        self.settings = Settings(db_path=self.db_path, index_path=ROOT_DIR / "index.html", open_browser=False)
        self.app = create_app(self.settings, start_scheduler=False)
        self.client_cm = TestClient(self.app)
        self.client = self.client_cm.__enter__()

    def tearDown(self):
        self.client_cm.__exit__(None, None, None)
        self.tmpdir.cleanup()

    def test_url_normalization_variants(self):
        self.assertEqual(normalize_target_url("example.com")[0], "https://example.com")
        self.assertEqual(normalize_target_url("  www.example.com/  ")[0], "https://www.example.com")
        self.assertEqual(normalize_target_url("HTTPS://Example.COM:443/")[0], "https://example.com")
        self.assertEqual(normalize_target_url("http://example.com:80/status?a=1")[0], "http://example.com/status?a=1")

        for bad in ("", "   ", "not a url", "http://", "invalidhost", "ftp://example.com", "javascript:alert(1)", "https://example.com:22"):
            with self.subTest(bad=bad):
                with self.assertRaises(UnsafeTargetError):
                    normalize_target_url(bad)

    def test_duplicate_detection_across_trailing_slash_and_case(self):
        with patch("socket.getaddrinfo", side_effect=_public_addr_info):
            r1 = self.client.post("/api/v2/targets", json={"url": "https://example.com/"})
            self.assertEqual(r1.status_code, 201)
            self.assertEqual(r1.json()["target"]["url"], "https://example.com")

            # Duplicate with uppercase, no scheme, or trailing slash
            for dup_url in ("https://example.com", "HTTPS://EXAMPLE.COM/", "example.com"):
                v = self.client.post("/api/v2/targets/verify", json={"url": dup_url, "check_reachability": False})
                self.assertEqual(v.status_code, 200)
                self.assertTrue(v.json()["duplicate"])
                self.assertEqual(v.json()["status_category"], "already_exists")
                self.assertFalse(v.json()["can_save"])

                p = self.client.post("/api/v2/targets", json={"url": dup_url})
                self.assertEqual(p.status_code, 409)

    def test_verify_distinguishes_http_errors_redirects_tls_and_timeouts(self):
        with patch("socket.getaddrinfo", side_effect=socket.gaierror("NXDOMAIN")):
            nx = self.client.post("/api/v2/targets/verify", json={"url": "nonexistent-domain-12345.invalid"})
            self.assertEqual(nx.json()["status_category"], "dns_unresolvable")
            self.assertFalse(nx.json()["can_save"])

        for code in (403, 404, 429):
            with patch("socket.getaddrinfo", side_effect=_public_addr_info), patch(
                "websentinel.assessor.probe_target_detailed", return_value=_mock_probe(code=code, is_up=0, err_type=f"http_{code // 100}xx")
            ):
                r = self.client.post("/api/v2/targets/verify", json={"url": "https://example.com"})
                self.assertEqual(r.json()["status_category"], "http_error_reachable")
                self.assertTrue(r.json()["can_save"])
                self.assertEqual(r.json()["http_status"], code)

        with patch("socket.getaddrinfo", side_effect=_public_addr_info), patch(
            "websentinel.assessor.probe_target_detailed", return_value=_mock_probe(code=200, is_up=1, redirects=2)
        ):
            rd = self.client.post("/api/v2/targets/verify", json={"url": "https://example.com"})
            self.assertEqual(rd.json()["status_category"], "redirected")
            self.assertTrue(rd.json()["can_save"])

        with patch("socket.getaddrinfo", side_effect=_public_addr_info), patch(
            "websentinel.assessor.probe_target_detailed",
            return_value=_mock_probe(code=0, is_up=0, err_type="tls_error", err_msg="certificate has expired", tls_days=-5),
        ):
            tl = self.client.post("/api/v2/targets/verify", json={"url": "https://example.com"})
            self.assertEqual(tl.json()["status_category"], "tls_error")
            self.assertFalse(tl.json()["tls_valid"])
            self.assertTrue(tl.json()["can_save"])

        with patch("socket.getaddrinfo", side_effect=_public_addr_info), patch(
            "websentinel.assessor.probe_target_detailed",
            return_value=_mock_probe(code=0, is_up=0, err_type="timeout", err_msg="timed out", tls_days=None),
        ):
            to = self.client.post("/api/v2/targets/verify", json={"url": "https://example.com"})
            self.assertEqual(to.json()["status_category"], "temporary_unreachable")
            self.assertTrue(to.json()["can_save"])


if __name__ == "__main__":
    unittest.main()
