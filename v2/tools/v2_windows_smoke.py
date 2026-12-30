"""Clean-folder, hidden-window Windows integration test. Uses only the loopback service."""

import argparse
import hashlib
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing, contextmanager
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, build_opener


@contextmanager
def launched(exe: Path):
    root = exe.parent
    stop, info, error = (root / ("pulse-test." + name) for name in ("stop", "url", "error"))
    for path in (stop, info, error):
        path.unlink(missing_ok=True)
    env = {
        k: v for k, v in os.environ.items() if not k.upper().startswith(("PULSE_", "PYTHON", "DJANGO"))
    }
    env.update(PATH=str(Path(os.environ["SystemRoot"]) / "System32"), LOCALAPPDATA=str(root / "profile"))
    process = subprocess.Popen(
        [str(exe), "--smoke-test"], cwd=root, env=env, creationflags=subprocess.CREATE_NO_WINDOW
    )
    try:
        until = time.monotonic() + 100
        while not info.is_file():
            if error.is_file():
                raise RuntimeError(error.read_text(encoding="utf-8"))
            if process.poll() is not None or time.monotonic() > until:
                raise RuntimeError(f"Packaged start failed, exit {process.poll()}")
            time.sleep(0.2)
        url = info.read_text("ascii")
        assert re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/", url), "Unexpected listener"
        yield url
    finally:
        stop.touch()
        try:
            code = process.wait(timeout=25)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise
    if code != 0:
        raise RuntimeError(
            error.read_text(encoding="utf-8") if error.exists() else f"Stop failed, exit {code}"
        )
    with socket.socket() as client:
        client.settimeout(1)
        assert client.connect_ex(("127.0.0.1", urlsplit(url).port)) != 0, "Listener survived shutdown"


def check(path: Path, source: Path | None, preview: bool):
    with path.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    assert path.with_suffix(".exe.sha256").read_text("ascii") == f"{digest}  {path.name}\n"
    password = secrets.token_urlsafe(18)
    with tempfile.TemporaryDirectory(prefix="Pulse 2 test ") as folder:
        root = Path(folder)
        exe = Path(shutil.copy2(path, root))
        for visit in ("register", "login"):
            with launched(exe) as base:
                browser = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

                def get(path, form=None):
                    body = None if form is None else urlencode(form).encode()
                    with browser.open(base + path, data=body, timeout=15) as response:
                        assert response.geturl().startswith(base)
                        return response.read()

                assert b'"ok"' in get("health/")
                if not preview:
                    from tools.v2_package import inspect_bundle

                    data = get("source/")
                    print("Embedded source commit", inspect_bundle(data))
                    if source:
                        assert data == source.read_bytes()
                page = get(visit + "/").decode()
                for asset in set(re.findall(r'["\'](/static/[\w.-]+)', page)):
                    assert len(get(asset[1:])) > 30
                csrf = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)
                assert csrf, "Missing CSRF"
                result = get(
                    visit + "/",
                    dict(username="fixture-user", password=password, csrfmiddlewaretoken=csrf.group(1)),
                )
                if visit == "register":
                    assert b"recovery code" in result.lower(), "Registration failed"
                assert b"My sites" in get(""), "Account workspace missing"
                assert get("export/").strip().startswith(b"{"), "No account export"
                assert (root / "test-home/v2.sqlite3").is_file()
                print(f"Packaged {visit}, dashboard, health, assets and export passed", flush=True)
            with closing(
                sqlite3.connect((root / "test-home/v2.sqlite3").as_uri() + "?mode=ro", uri=True)
            ) as db:
                assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
                assert db.execute("SELECT COUNT(*) FROM auth_user").fetchone() == (1,)
                assert db.execute("SELECT COUNT(*) FROM monitor_site").fetchone() == (0,)
                assert db.execute("SELECT heartbeat FROM monitor_runtime WHERE id=1").fetchone()[0]
        assert not (root / "profile/Pulse2").exists()
    print(f"Clean-folder restart, persisted login and shutdown passed. SHA-256 {digest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    check(args.exe.resolve(), args.source, args.preview)
