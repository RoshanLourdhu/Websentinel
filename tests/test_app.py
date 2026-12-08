import csv
import io
import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

import app


_DEFAULT_DB = app.ROOT / "sentinel.db"
_DB_EXISTED_BEFORE_TESTS = _DEFAULT_DB.exists()


def tearDownModule():
    """Remove sentinel.db if it was only created empty by importing app during tests."""
    if not _DB_EXISTED_BEFORE_TESTS and _DEFAULT_DB.exists():
        try:
            with sqlite3.connect(_DEFAULT_DB) as conn:
                count = conn.execute("SELECT COUNT(*) FROM checks").fetchone()[0]
            if count == 0:
                _DEFAULT_DB.unlink()
        except OSError:
            pass


class WebSentinelTestCase(unittest.TestCase):
    """Unit and HTTP handler tests for WebSentinel."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.test_root = Path(self.tmpdir.name)
        self.test_db_path = self.test_root / "test_sentinel.db"
        conn = sqlite3.connect(self.test_db_path)
        try:
            with conn:
                conn.executescript(
                    "CREATE TABLE IF NOT EXISTS checks("
                    "id INTEGER PRIMARY KEY, site TEXT, ts TEXT, code INTEGER, "
                    "ms REAL, ok INTEGER, error TEXT, tls_days INTEGER);"
                    "CREATE INDEX IF NOT EXISTS idx ON checks(site,id);"
                )
        finally:
            conn.close()

        self._conns = []

        def make_test_db():
            c = sqlite3.connect(self.test_db_path, timeout=20, check_same_thread=False)
            c.row_factory = sqlite3.Row
            self._conns.append(c)
            return c

        self.db_patcher = patch.object(app, "db", side_effect=make_test_db)
        self.db_patcher.start()

    def tearDown(self):
        self.db_patcher.stop()
        for conn in self._conns:
            conn.close()
        self.tmpdir.cleanup()

    def test_probe_success_and_tls_days(self):
        """probe() records HTTP 200 as ok=1 and computes positive TLS days remaining."""
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        future_dt = datetime.now(timezone.utc) + timedelta(days=45)
        cert_not_after = future_dt.strftime("%b %d %H:%M:%S %Y GMT")

        mock_tls_sock = MagicMock()
        mock_tls_sock.getpeercert.return_value = {"notAfter": cert_not_after}
        mock_tls_sock.__enter__ = MagicMock(return_value=mock_tls_sock)
        mock_tls_sock.__exit__ = MagicMock(return_value=False)

        mock_raw_sock = MagicMock()
        mock_raw_sock.__enter__ = MagicMock(return_value=mock_raw_sock)
        mock_raw_sock.__exit__ = MagicMock(return_value=False)

        mock_ctx = MagicMock()
        mock_ctx.wrap_socket.return_value = mock_tls_sock

        with patch("urllib.request.urlopen", return_value=mock_resp), patch(
            "socket.create_connection", return_value=mock_raw_sock
        ), patch("ssl.create_default_context", return_value=mock_ctx):
            site, ts, code, ms, ok, error, tls_days = app.probe("https://example.com")

        self.assertEqual(site, "https://example.com")
        self.assertTrue(ts)
        self.assertEqual(code, 200)
        self.assertGreaterEqual(ms, 0.0)
        self.assertEqual(ok, 1)
        self.assertEqual(error, "")
        self.assertIsNotNone(tls_days)
        self.assertGreaterEqual(tls_days, 44)

    def test_probe_http_error(self):
        """probe() records HTTP 5xx errors as ok=0 with status code and error text."""
        http_err = urllib.error.HTTPError(
            "https://example.com", 503, "Service Unavailable", {}, None
        )
        with patch("urllib.request.urlopen", side_effect=http_err), patch(
            "socket.create_connection", side_effect=OSError("no tls")
        ):
            _, _, code, _, ok, error, tls_days = app.probe("https://example.com")

        self.assertEqual(code, 503)
        self.assertEqual(ok, 0)
        self.assertIn("503", error)
        self.assertIsNone(tls_days)

    def test_probe_network_failure(self):
        """probe() records connection failures with code=0 and ok=0."""
        with patch(
            "urllib.request.urlopen", side_effect=urllib.error.URLError("timed out")
        ), patch("socket.create_connection", side_effect=OSError("timed out")):
            _, _, code, _, ok, error, tls_days = app.probe("https://example.com")

        self.assertEqual(code, 0)
        self.assertEqual(ok, 0)
        self.assertIn("timed out", error)
        self.assertIsNone(tls_days)

    def test_snapshot_metrics_and_incident_starts(self):
        """snapshot() aggregates uptime, latency, hours, and only incident starts."""
        target = app.SITES[0]
        rows = [
            (target, "2026-12-08T10:00:00+00:00", 200, 100.0, 1, "", 60),
            (target, "2026-12-08T10:05:00+00:00", 500, 250.0, 0, "HTTP 500", 60),
            (target, "2026-12-08T10:10:00+00:00", 500, 300.0, 0, "HTTP 500", 60),
            (target, "2026-12-08T11:00:00+00:00", 200, 200.0, 1, "", 60),
        ]
        with app.db() as conn:
            conn.executemany(
                "INSERT INTO checks(site,ts,code,ms,ok,error,tls_days) VALUES(?,?,?,?,?,?,?)",
                rows,
            )

        snap = app.snapshot()
        site_entry = next(s for s in snap["sites"] if s["site"] == target)
        self.assertEqual(site_entry["samples"], 4)
        self.assertEqual(site_entry["uptime"], 50.0)
        self.assertEqual(site_entry["avg_ms"], 150.0)
        self.assertEqual(site_entry["failures"], 2)
        self.assertEqual(len(snap["incidents"]), 1)
        self.assertEqual(snap["incidents"][0]["ts"], "2026-12-08T10:05:00+00:00")
        self.assertEqual([h["hour"] for h in snap["hours"]], ["10", "11"])

    def test_http_endpoints(self):
        """HTTP handler serves dashboard, JSON API, CSV export, POST /check, and 404."""
        with app.db() as conn:
            conn.execute(
                "INSERT INTO checks(site,ts,code,ms,ok,error,tls_days) VALUES(?,?,?,?,?,?,?)",
                (app.SITES[0], "2026-12-08T12:00:00+00:00", 200, 85.5, 1, "", 90),
            )

        server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{port}"

            with urllib.request.urlopen(f"{base}/") as resp:
                self.assertEqual(resp.status, 200)
                html = resp.read().decode("utf-8")
                self.assertIn("WEBSENTINEL", html)

            with urllib.request.urlopen(f"{base}/api") as resp:
                self.assertEqual(resp.status, 200)
                payload = json.loads(resp.read().decode("utf-8"))
                self.assertIn("sites", payload)
                self.assertIn("hours", payload)
                self.assertIn("incidents", payload)
                self.assertIn("running", payload)

            with urllib.request.urlopen(f"{base}/report.csv") as resp:
                self.assertEqual(resp.status, 200)
                csv_text = resp.read().decode("utf-8")
                parsed = list(csv.reader(io.StringIO(csv_text)))
                self.assertEqual(
                    parsed[0],
                    ["site", "UTC timestamp", "HTTP code", "response ms", "success", "error", "TLS days"],
                )
                self.assertEqual(len(parsed), 2)

            with patch.object(app, "cycle") as mock_cycle:
                req = urllib.request.Request(f"{base}/check", data=b"", method="POST")
                with urllib.request.urlopen(req) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.read(), b"{}")
                mock_cycle.assert_called()

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"{base}/does-not-exist")
            self.assertEqual(ctx.exception.code, 404)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
