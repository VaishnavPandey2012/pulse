"""Command line entry point. Requires only Python for offline verification."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from . import __version__, probe
from .decision import Record, utc
from .server import WEB, serve
from .service import DEMO_REV, Service, validate
from .stamp import stamp
from .store import Store, private_create
from .views import snapshot

CODES = {"verified": 0, "mismatch": 1, "unverified": 3, "unreachable": 4, "pending": 5}


def display(row: Record, machine: bool = False) -> None:
    if machine:
        print(json.dumps(row))
        return
    print(
        f"{row['checked_at']}  {row.get('url', row['final_url'])}  HTTP {row['status'] or '—'}  {row['latency_ms']} ms"
    )
    print(
        f"  {row['verdict'].upper()}  expected {row['expected'] or '—'}  observed {row['observed'] or '—'}"
    )
    print(f"  {row['evidence']}  {row['action']}")


def check_page(url: str, expected: str, args: argparse.Namespace) -> Record:
    """Optional bounded propagation sampling for a single CI job."""
    if not 0 <= args.wait <= 600:
        raise ValueError("Choose a propagation wait between 0 and 600 seconds.")
    deadline = time.monotonic() + args.wait
    samples = 0
    while True:
        result = probe.check(
            url,
            expected,
            mode=args.mode,
            hosts=args.allow_host,
            timeout=args.timeout,
            retries=args.retries,
            fixture=args.fixture,
        )
        samples += 1
        left = deadline - time.monotonic()
        if (
            left <= 0
            or result["verdict"] not in ("mismatch", "unverified")
            or result["reachability"] != "up"
        ):
            return dict(result, samples=samples)
        # Only re-sample a reachable page. Never retry a blocked destination.
        time.sleep(min(left, 30))


def transcript() -> None:
    print("SIMULATION · successful deployment b82f614 · no external requests")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "simulation.db"
        app = Service(Store(path), [])
        app.demo("start")
        app.demo("advance")
        for check in reversed(snapshot(app)["monitors"][0]["checks"]):
            display(check)
        app.store.close()
        app = Service(Store(path), [])
        incidents = snapshot(app)["monitors"][0]["incidents"]
        if len(incidents) != 1 or incidents[0]["closed_at"]:
            raise RuntimeError("Incident did not survive restart.")
        print(f"Reopened database · 1 open incident #{incidents[0]['id']}")
        app.demo("recover")
        m = snapshot(app)["monitors"][0]
        display(m["latest"])
        if len(m["incidents"]) != 1 or not m["incidents"][0]["closed_at"]:
            raise RuntimeError("Incident did not resolve.")
        print("Two matches · 1 incident resolved")
        app.demo("missing")
        display(snapshot(app)["monitors"][0]["latest"])
        app.store.close()


def build() -> None:
    if (WEB / "index.html").is_file():
        return
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise ValueError(
            "Install Node/npm to build the dashboard, or run python -m pulse demo --headless."
        )
    if not (WEB.parent / "node_modules").is_dir():
        subprocess.run([npm, "ci", "--no-fund", "--no-audit"], cwd=WEB.parent, check=True)
    subprocess.run([npm, "run", "build"], cwd=WEB.parent, check=True)


@contextmanager
def instance(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.with_suffix(path.suffix + ".lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("This database already has an active worker.") from exc
        yield


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m pulse", description="Did the deployment reach visitors?")
    p.add_argument("--version", action="version", version=__version__)
    subs = p.add_subparsers(dest="command", required=True)
    for name in ("demo", "serve", "check", "stamp", "backup", "restore", "export", "cleanup"):
        cmd = subs.add_parser(name)
        if name in ("demo", "serve", "backup", "restore", "export", "cleanup"):
            cmd.add_argument(
                "--db", type=Path, default=Path(".pulse") / ("demo.db" if name == "demo" else "pulse.db")
            )
        if name in ("serve", "check"):
            cmd.add_argument("--allow-host", action="append", default=[])
        if name in ("demo", "serve"):
            cmd.add_argument("--port", type=int, default=8765)
            cmd.add_argument("--no-browser", action="store_true")
        if name == "demo":
            cmd.add_argument(
                "--headless", action="store_true", help="Run disposable scenario without UI"
            )
        if name == "check":
            cmd.add_argument("url", nargs="?")
            cmd.add_argument("--fixture", choices=probe.FIXTURES)
            cmd.add_argument("--expected")
            cmd.add_argument("--mode", choices=["marker", "file", "text", "health"], default="marker")
            cmd.add_argument("--json", action="store_true")
            cmd.add_argument(
                "--wait",
                type=int,
                default=0,
                metavar="SECONDS",
                help="Sample reachable stale or unmarked pages for up to 600s before the final check",
            )
            cmd.add_argument("--timeout", type=int, default=8)
            cmd.add_argument("--retries", type=int, default=1)
        if name in ("stamp", "backup", "restore", "export"):
            cmd.add_argument("file", type=Path)
        if name == "stamp":
            cmd.add_argument("--revision", required=True)
            cmd.add_argument("--version-file", type=Path)
    return p


def main() -> int:
    args = parser().parse_args()
    if args.command == "check":
        if args.fixture and args.url:
            raise ValueError("Choose either a fixture or an approved URL.")
        url = probe.DEMO_URL if args.fixture else args.url
        expected = args.expected if args.expected is not None else DEMO_REV if args.fixture else ""
        if args.fixture and (args.mode != "marker" or not probe.REVISION.fullmatch(expected)):
            raise ValueError("The fixture requires marker mode and a valid public revision.")
        if not args.fixture:
            validate(
                dict(
                    name="CLI",
                    url=url,
                    expected=expected,
                    mode=args.mode,
                    timeout_s=args.timeout,
                    retries=args.retries,
                ),
                args.allow_host,
            )
        check = check_page(url, expected, args)
        display(
            dict(check, checked_at=utc(), url=url, expected=expected, simulated=bool(args.fixture)),
            args.json,
        )
        return CODES[check["verdict"]]
    if args.command == "stamp":
        stamp(args.file, args.revision, args.version_file)
        return 0
    if args.command == "demo" and args.headless:
        transcript()
        return 0
    db = args.db.resolve()
    if args.command == "restore":
        if not args.file.is_file() or db.exists():
            raise ValueError("Provide an existing backup and a new database path.")
        db.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        import sqlite3

        source = sqlite3.connect(args.file.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            source.execute("PRAGMA trusted_schema=OFF")
            if (
                source.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                or not source.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='monitors'"
                ).fetchone()
            ):
                raise ValueError("Invalid backup.")
            os.close(private_create(db))
            dest = sqlite3.connect(db)
            try:
                source.backup(dest)
            finally:
                dest.close()
        finally:
            source.close()
        return 0
    if args.command in ("serve", "demo"):
        build()
    elif not db.is_file():
        raise ValueError("Database does not exist.")
    with instance(db):
        store = Store(db)
        try:
            if args.command == "backup":
                store.backup(args.file)
            elif args.command == "export":
                with os.fdopen(private_create(args.file), "w", encoding="utf8") as output:
                    json.dump(store.export(), output, indent=2)
            elif args.command == "cleanup":
                print(f"Removed {store.cleanup()} expired observations.")
            else:
                hosts = sorted({host.lower() for host in getattr(args, "allow_host", [])})
                for host in hosts:
                    probe.validate_url(f"https://{host}/", hosts)
                service = Service(store, hosts)
                if args.command == "demo" and not snapshot(service)["demo"]:
                    service.demo("advance")
                serve(service, args.port, not args.no_browser)
        finally:
            store.close()
    return 0


if __name__ == "__main__":
    import sqlite3

    try:
        sys.exit(main())
    except (ValueError, OSError, sqlite3.Error, subprocess.CalledProcessError) as problem:
        print(f"Pulse: {problem}", file=sys.stderr)
        sys.exit(2)
