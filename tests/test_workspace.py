import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from watch.storage import backup, connect, migrate, verify


class WorkspaceTests(unittest.TestCase):
    def test_separate_restore_and_refuse_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "service.db"
            migrate(path)
            migrate(path)
            with closing(connect(path)) as db:
                db.execute("INSERT INTO operations VALUES ('test', 42)")
                duplicate = path.with_suffix(".copy")
                backup(path, duplicate)
                with self.assertRaises(FileExistsError):
                    backup(path, duplicate)
            with closing(connect(duplicate)) as db:
                self.assertEqual(verify(db), 1)
                self.assertEqual(db.execute("SELECT value FROM operations").fetchone()[0], 42)
                db.execute("PRAGMA user_version=100")
            with self.assertRaises(ValueError):
                migrate(duplicate)

    def test_refuses_other_databases(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.db"
            with closing(sqlite3.connect(path)) as db:
                db.executescript(Path("pulse/migrations/001.sql").read_text())
            with self.assertRaises(ValueError):
                migrate(path)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("PRAGMA application_id").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT count(*) FROM monitors").fetchone()[0], 0)
