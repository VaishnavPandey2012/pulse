"""Native service manager. Run the worker independently or supervise both processes."""

import argparse
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path


def check_existing(database):
    """Refuse another application's file or a newer schema before applying migrations."""
    if not database.exists() or not database.stat().st_size:
        return
    from django.db.migrations.loader import MigrationLoader

    known = MigrationLoader(None).disk_migrations
    connection = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
    try:
        tables = {
            row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if not tables:
            return
        if "django_migrations" not in tables:
            raise ValueError("Unrelated database")
        versions = set(connection.execute("SELECT app, name FROM django_migrations"))
        if not any(app == "monitor" for app, _ in versions) or versions - known.keys():
            raise ValueError("Unknown database schema")
    finally:
        connection.close()


def copy_database(source, destination):
    if not source.is_file():
        raise ValueError("Source database missing.")
    check_existing(source)
    with open(os.open(destination, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "wb"):
        pass
    src = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
    dst = sqlite3.connect(destination)
    try:
        if not src.execute("SELECT 1 FROM django_migrations WHERE app='monitor'").fetchone():
            raise ValueError("Expected a Pulse 2 database.")
        src.backup(dst)
        if (
            dst.execute("PRAGMA integrity_check").fetchone() != ("ok",)
            or dst.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("Backup integrity check failed.")
    finally:
        src.close()
        dst.close()


def run_worker(once):
    from django.contrib.sessions.models import Session
    from django.db import close_old_connections
    from django.utils.timezone import now

    from .models import Throttle
    from .worker import tick

    cleanup_at = 0
    while True:
        if time.monotonic() >= cleanup_at:
            Throttle.objects.filter(until__lt=now()).delete()
            Session.objects.filter(expire_date__lt=now()).delete()
            cleanup_at = time.monotonic() + 3600
        count = tick()
        close_old_connections()
        if once:
            print(f"Completed {count} jobs.")
            break
        time.sleep(0.25 if count else 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=["start", "web", "worker", "once", "migrate", "backup", "restore"]
    )
    parser.add_argument("path", type=Path, nargs="?")
    parser.add_argument("--port", type=int, default=8790)
    args = parser.parse_args()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "monitor.settings")
    import django

    django.setup()
    from django.conf import settings
    from django.core.management import call_command
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    database = settings.HOME / "v2.sqlite3"
    if args.command in {"backup", "restore"}:
        if not args.path:
            parser.error("Specify a backup path.")
        backup = args.path.resolve()
        try:
            copy_database(*((database, backup) if args.command == "backup" else (backup, database)))
        except (ValueError, sqlite3.Error, OSError) as exc:
            parser.error(
                f"Copy failed ({type(exc).__name__}). Use a trusted source and a new destination."
            )
        print("Database copied and verified.")
        return
    try:
        check_existing(database)
    except (ValueError, sqlite3.Error, OSError):
        parser.error(
            "Unrecognized database. Check the installation and restore a matching backup to a new home."
        )
    if args.command in {"start", "migrate"}:
        call_command("migrate", interactive=False, verbosity=0)
        if args.command == "migrate":
            return
    executor = MigrationExecutor(connection)
    if executor.migration_plan(executor.loader.graph.leaf_nodes()) or any(
        app == "monitor" and (app, name) not in executor.loader.disk_migrations
        for app, name in executor.loader.applied_migrations
    ):
        parser.error("Database version mismatch. Check migrations and backup before starting.")
    connection.close()
    if args.command in {"worker", "once"}:
        run_worker(args.command == "once")
        return
    from django.core.wsgi import get_wsgi_application
    from waitress import serve

    worker = None
    if settings.HOST and not os.getenv("PULSE_V2_SOURCE"):
        parser.error("An HTTPS deployment must offer its matching source archive.")
    if args.command == "start":
        worker = subprocess.Popen([sys.executable, "-m", "monitor", "worker"])
    try:
        bind = "0.0.0.0" if os.getenv("PULSE_V2_CONTAINER") == "yes" else "127.0.0.1"
        print(f"Pulse 2.1 · http://127.0.0.1:{args.port}/ · Ctrl+C to stop", flush=True)
        serve(
            get_wsgi_application(),
            host=bind,
            port=args.port,
            threads=6,
            connection_limit=64,
            max_request_body_size=2100000,
            max_request_header_size=16384,
            channel_timeout=30,
            url_scheme="https" if settings.HOST else "http",
        )
    finally:
        if worker and worker.poll() is None:
            worker.terminate()
            worker.wait(timeout=15)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
