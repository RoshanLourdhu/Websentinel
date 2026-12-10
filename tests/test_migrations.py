import sqlite3
import tempfile
import unittest
from pathlib import Path

from websentinel.config import DEFAULT_SITES
from websentinel.migrations import SCHEMA_VERSION, init_db
from websentinel.storage import get_connection, get_schema_version, get_targets


class MigrationsTestCase(unittest.TestCase):
    """Tests for fresh schema initialization and v1-to-v2 database migration."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "sentinel.db"

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_fresh_db_initializes_seven_tables_and_seeds_targets(self):
        summary = init_db(self.db_path)
        self.assertEqual(summary["schema_version"], SCHEMA_VERSION)
        self.assertFalse(summary["migrated_from_v1"])
        self.assertEqual(summary["seeded_targets"], len(DEFAULT_SITES))

        with get_connection(self.db_path) as conn:
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table';"
                ).fetchall()
            }
        expected = {
            "targets",
            "checks",
            "target_assessments",
            "incidents",
            "alerts",
            "network_measurements",
            "model_predictions",
        }
        self.assertTrue(expected.issubset(tables))
        self.assertEqual(len(get_targets(self.db_path)), len(DEFAULT_SITES))
        self.assertEqual(get_schema_version(self.db_path), SCHEMA_VERSION)

    def test_legacy_v1_migration_creates_backup_and_preserves_rows(self):
        conn = sqlite3.connect(self.db_path)
        try:
            with conn:
                conn.executescript(
                    "CREATE TABLE checks(id INTEGER PRIMARY KEY, site TEXT, ts TEXT, "
                    "code INTEGER, ms REAL, ok INTEGER, error TEXT, tls_days INTEGER);"
                    "CREATE INDEX idx ON checks(site, id);"
                )
                conn.execute(
                    "INSERT INTO checks(site, ts, code, ms, ok, error, tls_days) VALUES(?,?,?,?,?,?,?)",
                    ("https://www.python.org", "2026-12-08T07:13:05+00:00", 200, 120.5, 1, "", 68),
                )
                conn.execute(
                    "INSERT INTO checks(site, ts, code, ms, ok, error, tls_days) VALUES(?,?,?,?,?,?,?)",
                    ("https://custom-legacy.example", "2026-12-08T07:14:00+00:00", 503, 450.0, 0, "HTTP 503", None),
                )
        finally:
            conn.close()

        summary = init_db(self.db_path)
        self.assertTrue(summary["migrated_from_v1"])
        self.assertEqual(summary["migrated_rows"], 2)
        self.assertIsNotNone(summary["backup_path"])
        self.assertTrue(Path(summary["backup_path"]).exists())

        with get_connection(self.db_path) as conn:
            null_targets = conn.execute(
                "SELECT COUNT(*) FROM checks WHERE target_id IS NULL;"
            ).fetchone()[0]
            self.assertEqual(null_targets, 0)

        # Idempotent re-run
        second = init_db(self.db_path)
        self.assertFalse(second["migrated_from_v1"])
        self.assertEqual(second["migrated_rows"], 0)


if __name__ == "__main__":
    unittest.main()
