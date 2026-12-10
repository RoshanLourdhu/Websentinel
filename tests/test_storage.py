import sqlite3
import tempfile
import unittest
from pathlib import Path

from websentinel.migrations import init_db
from websentinel.storage import get_connection, get_csv_rows, get_snapshot, get_targets, insert_checks


class StorageTestCase(unittest.TestCase):
    """Tests for SQLite WAL connection management and repository queries."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test.db"
        init_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_wal_and_foreign_keys_enabled(self):
        with get_connection(self.db_path) as conn:
            mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
            fk = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        self.assertEqual(str(mode).lower(), "wal")
        self.assertEqual(fk, 1)

    def test_foreign_key_constraint_enforced(self):
        with self.assertRaises(sqlite3.IntegrityError):
            insert_checks(
                self.db_path,
                [
                    {
                        "target_id": 99999,
                        "sweep_id": "s1",
                        "is_retry": 0,
                        "checked_at": "2026-12-10T00:00:00+00:00",
                        "status_code": 200,
                        "is_up": 1,
                        "total_ms": 50.0,
                        "tls_days_remaining": 60,
                        "error_type": None,
                        "error_message": "",
                    }
                ],
            )

    def test_snapshot_and_csv_rows_parity(self):
        targets = get_targets(self.db_path)
        t0 = targets[0]
        insert_checks(
            self.db_path,
            [
                {
                    "target_id": t0["id"],
                    "sweep_id": "s1",
                    "is_retry": 0,
                    "checked_at": "2026-12-10T10:00:00+00:00",
                    "status_code": 200,
                    "is_up": 1,
                    "total_ms": 100.0,
                    "tls_days_remaining": 60,
                    "error_type": None,
                    "error_message": "",
                },
                {
                    "target_id": t0["id"],
                    "sweep_id": "s2",
                    "is_retry": 0,
                    "checked_at": "2026-12-10T10:05:00+00:00",
                    "status_code": 500,
                    "is_up": 0,
                    "total_ms": 250.0,
                    "tls_days_remaining": 60,
                    "error_type": "http_5xx",
                    "error_message": "HTTP 500",
                },
                {
                    "target_id": t0["id"],
                    "sweep_id": "s3",
                    "is_retry": 0,
                    "checked_at": "2026-12-10T10:10:00+00:00",
                    "status_code": 500,
                    "is_up": 0,
                    "total_ms": 300.0,
                    "tls_days_remaining": 60,
                    "error_type": "http_5xx",
                    "error_message": "HTTP 500",
                },
                {
                    "target_id": t0["id"],
                    "sweep_id": "s4",
                    "is_retry": 0,
                    "checked_at": "2026-12-10T11:00:00+00:00",
                    "status_code": 200,
                    "is_up": 1,
                    "total_ms": 200.0,
                    "tls_days_remaining": 60,
                    "error_type": None,
                    "error_message": "",
                },
            ],
        )

        snap = get_snapshot(self.db_path, running=False)
        site_entry = next(s for s in snap["sites"] if s["site"] == t0["url"])
        self.assertEqual(site_entry["samples"], 4)
        self.assertEqual(site_entry["uptime"], 50.0)
        self.assertEqual(site_entry["avg_ms"], 150.0)
        self.assertEqual(site_entry["failures"], 2)
        self.assertEqual(len(snap["incidents"]), 1)
        self.assertEqual(snap["incidents"][0]["ts"], "2026-12-10T10:05:00+00:00")
        self.assertEqual([h["hour"] for h in snap["hours"]], ["10", "11"])

        csv_rows = get_csv_rows(self.db_path)
        self.assertEqual(len(csv_rows), 4)
        self.assertEqual(csv_rows[0][0], t0["url"])


if __name__ == "__main__":
    unittest.main()
