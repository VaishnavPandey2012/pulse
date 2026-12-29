"""A private SQLite workspace, independent of every released desktop schema."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

APP_ID = 0x50554C32
MIGRATIONS = Path(__file__).with_name("migrations")


def connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA secure_delete=ON")
    return db


@contextmanager
def transaction(db: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise


def verify(db: sqlite3.Connection) -> int:
    if db.execute("PRAGMA application_id").fetchone()[0] != APP_ID:
        raise ValueError("Not a Pulse service database")
    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Database integrity check failed")
    return int(db.execute("PRAGMA user_version").fetchone()[0])


def create(path: Path) -> None:
    path.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))


def migrate(path: Path) -> None:
    try:
        create(path)
    except FileExistsError:
        pass
    with closing(connect(path)) as db:
        steps = sorted(MIGRATIONS.glob("*.sql"))
        with transaction(db):
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version or db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                verify(db)
            if version > len(steps):
                raise ValueError("Newer schema. Restore a compatible backup to a new file.")
            db.execute(f"PRAGMA application_id={APP_ID}")
            for number, step in enumerate(steps, 1):
                if number <= version:
                    continue
                if int(step.stem) != number:
                    raise ValueError("Migration sequence is incomplete")
                statement = ""
                for line in step.read_text(encoding="utf-8").splitlines(keepends=True):
                    statement += line
                    if sqlite3.complete_statement(statement):
                        db.execute(statement)
                        statement = ""
                if statement.strip():
                    raise ValueError("Unfinished SQL migration")
                db.execute(f"PRAGMA user_version={number}")
            verify(db)
        db.execute("PRAGMA journal_mode=WAL")


def backup(source: Path, target: Path) -> None:
    if not source.is_file():
        raise ValueError("Database does not exist")
    with closing(connect(source)) as db:
        verify(db)
        create(target)
        with closing(connect(target)) as copy:
            db.backup(copy)
            verify(copy)
