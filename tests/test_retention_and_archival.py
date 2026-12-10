from datetime import datetime, timedelta, timezone
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from websentinel.dataset import (
    get_dataset_quality_and_readiness,
    load_archived_checks,
    prune_old_records,
)
from websentinel.migrations import SCHEMA_VERSION, create_backup, init_db
from websentinel.storage import get_connection, get_targets, insert_checks


class RetentionAndArchivalTestCase(unittest.TestCase):
    """Tests for Section H: backup/restore, integrity, FK checks, retention, and archival."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.db_path = self.root / "test_sentinel.db"
        self.archive_dir = self.root / "archives"
        init_db(self.db_path)
        self.target = get_targets(self.db_path)[0]

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_backup_restore_and_integrity_on_temp_copy(self):
        insert_checks(
            self.db_path,
            [
                {
                    "target_id": self.target["id"],
                    "sweep_id": "s1",
                    "is_retry": 0,
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                    "status_code": 200,
                    "is_up": 1,
                    "total_ms": 110.0,
                }
            ],
        )
        bak = create_backup(self.db_path)
        self.assertTrue(bak.exists())

        # Mutate copy and restore from backup
        with get_connection(self.db_path) as conn:
            conn.execute("DELETE FROM checks;")
        shutil.copy2(bak, self.db_path)

        with get_connection(self.db_path) as conn:
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM checks;").fetchone()[0], 1)

    def test_retention_archives_old_records_without_premature_deletion(self):
        now = datetime.now(timezone.utc)
        old_ts = (now - timedelta(days=120)).isoformat()
        recent_ts = (now - timedelta(days=5)).isoformat()

        insert_checks(
            self.db_path,
            [
                {
                    "target_id": self.target["id"],
                    "sweep_id": "old",
                    "is_retry": 0,
                    "checked_at": old_ts,
                    "status_code": 200,
                    "is_up": 1,
                    "total_ms": 90.0,
                },
                {
                    "target_id": self.target["id"],
                    "sweep_id": "recent",
                    "is_retry": 0,
                    "checked_at": recent_ts,
                    "status_code": 200,
                    "is_up": 1,
                    "total_ms": 95.0,
                },
            ],
        )

        res = prune_old_records(self.db_path, retention_days=90, archive_dir=self.archive_dir)
        self.assertEqual(res["archived_checks"], 1)
        self.assertEqual(res["deleted_checks"], 1)
        self.assertIsNotNone(res["archive_path"])
        self.assertIsNotNone(res["backup_path"])

        # Recent record remains in SQLite; old record is readable from archive
        with get_connection(self.db_path) as conn:
            remaining = conn.execute("SELECT checked_at FROM checks;").fetchall()
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["checked_at"], recent_ts)

        archived = load_archived_checks(self.archive_dir)
        self.assertEqual(len(archived), 1)
        self.assertEqual(archived[0]["checked_at"], old_ts)

        # ML readiness still reads SQLite cleanly
        q = get_dataset_quality_and_readiness(self.db_path)
        self.assertEqual(q["total_records"], 1)

    def test_migration_preserves_legacy_records_to_current_version(self):
        legacy_db = self.root / "legacy.db"
        conn = sqlite3.connect(legacy_db)
        try:
            with conn:
                conn.executescript(
                    "CREATE TABLE checks(id INTEGER PRIMARY KEY, site TEXT, ts TEXT, "
                    "code INTEGER, ms REAL, ok INTEGER, error TEXT, tls_days INTEGER);"
                )
                conn.execute(
                    "INSERT INTO checks(site, ts, code, ms, ok, error, tls_days) VALUES(?,?,?,?,?,?,?)",
                    ("https://www.python.org", "2026-12-08T07:13:05+00:00", 200, 100.0, 1, "", 60),
                )
        finally:
            conn.close()

        summary = init_db(legacy_db)
        self.assertEqual(summary["schema_version"], SCHEMA_VERSION)
        self.assertEqual(summary["migrated_rows"], 1)


if __name__ == "__main__":
    unittest.main()
