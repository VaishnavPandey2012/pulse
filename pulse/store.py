"""Small transactional repository. Network I/O is always outside the write lock."""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import RLock

from .decision import Record, offset, utc


def private_create(path: Path) -> int:
    """Reserve a new owner-only file before writing any local monitoring data."""
    return os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not path.exists():
            os.close(private_create(path))
        self.path = path
        self.lock = RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA trusted_schema=OFF")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        migrations = sorted(Path(__file__).with_name("migrations").glob("*.sql"))
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > len(migrations):
            self.db.close()
            raise ValueError("Database is newer than this build. Restore the pre-upgrade backup.")
        for migration in migrations[version:]:
            self.db.executescript(migration.read_text(encoding="utf8"))

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.lock, self.db as db:
            yield db

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def value(self, key: str, default: str = "") -> str:
        with self.lock:
            row = self.db.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
            return row[0] if row else default

    def set_value(self, key: str, value: str) -> None:
        with self.transaction() as db:
            db.execute("INSERT OR REPLACE INTO metadata VALUES (?,?)", (key, value))

    def get(self, mid: int) -> Record:
        with self.lock:
            row = self.db.execute("SELECT * FROM monitors WHERE id=?", (mid,)).fetchone()
            if row is None:
                raise ValueError("Monitor not found.")
            return dict(
                {"pages_workflow": ""} | json.loads(row["config"]),
                id=mid,
                next_check=row["next_check"],
                generation=row["generation"],
            )

    def save(self, m: Record, *, changed: bool = False) -> int:
        """Called within a transaction. Configuration edits invalidate in-flight checks."""
        config = json.dumps({k: v for k, v in m.items() if k not in ("id", "next_check", "generation")})
        if "id" not in m:
            cur = self.db.execute(
                "INSERT INTO monitors(config,next_check) VALUES (?,?)", (config, m["next_check"])
            )
            assert cur.lastrowid is not None
            return cur.lastrowid
        self.db.execute(
            "UPDATE monitors SET config=?, next_check=?, generation=generation+? WHERE id=?",
            (config, m["next_check"], int(changed), m["id"]),
        )
        return int(m["id"])

    def mail_file(self, notification: int) -> Path:
        return self.path.parent / "mail" / f"{self.path.name}-{notification}.eml"

    def cleanup(self, now: str | None = None) -> int:
        cutoff = offset(now or utc(), -int(self.value("retention_days", "30")) * 86400)
        with self.transaction() as db:
            captures = [
                row[0]
                for row in db.execute(
                    "SELECT id FROM notifications WHERE at < ? AND channel='capture' AND state='captured'",
                    (cutoff,),
                )
            ]
            deleted = db.execute("DELETE FROM checks WHERE at < ?", (cutoff,)).rowcount
            db.execute(
                """UPDATE monitors SET config=json_set(config,'$.last_check',NULL,'$.last_verified',NULL)
                      WHERE json_extract(config,'$.last_check') < ?""",
                (cutoff,),
            )
            db.execute("DELETE FROM deployments WHERE at < ?", (cutoff,))
            db.execute("DELETE FROM incidents WHERE closed_at < ?", (cutoff,))
            db.execute(
                "DELETE FROM notifications WHERE at < ? AND state NOT IN ('queued','retry','sending')",
                (cutoff,),
            )
            db.execute(
                "DELETE FROM events WHERE at < ? AND id NOT IN (SELECT MIN(id) FROM events GROUP BY incident_id)",
                (cutoff,),
            )
        for nid in captures:
            self.mail_file(nid).unlink(missing_ok=True)
        return deleted

    def backup(self, target: Path) -> None:
        if target.exists():
            raise ValueError("Choose a new backup path.")
        with self.lock:
            os.close(private_create(target))
            copy = sqlite3.connect(target)
            try:
                self.db.backup(copy)
                if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Backup integrity check failed.")
            finally:
                copy.close()

    def export(self) -> Record:
        with self.lock:
            tables = (
                "monitors",
                "checks",
                "deployments",
                "incidents",
                "events",
                "notifications",
                "attempts",
                "metadata",
            )
            return {
                table: [dict(row) for row in self.db.execute(f"SELECT * FROM {table}")]
                for table in tables
            }
