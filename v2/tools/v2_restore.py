"""Exercise native startup, shutdown, rollback and restoration without any approved site."""

import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


def run(folder):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PULSE_")}
    env.update(PULSE_V2_HOME=str(folder / "fresh"), PULSE_V2_SMTP="off")
    command = [sys.executable, "-m", "monitor"]

    def cli(*args, ok=True, extra=None):
        result = subprocess.run(
            [*command, *args], env={**env, **(extra or {})}, capture_output=True, timeout=90
        )
        if (result.returncode == 0) != ok:
            raise AssertionError((args, result.stderr[-600:]))

    cli("migrate", ok=False, extra={"PULSE_V2_BUDGET": "1"})
    cli("migrate", ok=False, extra={"PULSE_V2_PROVIDER": "paid"})
    other = folder / "legacy"
    other.mkdir()
    with sqlite3.connect(other / "v2.sqlite3") as legacy:
        legacy.execute("CREATE TABLE monitors (id INTEGER PRIMARY KEY)")
    legacy.close()
    original = (other / "v2.sqlite3").read_bytes()
    cli("migrate", ok=False, extra={"PULSE_V2_HOME": str(other)})
    assert (other / "v2.sqlite3").read_bytes() == original
    cli("migrate")
    db = folder / "fresh" / "v2.sqlite3"
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO monitor_runtime(id,warning,halted,manuals,checks) VALUES(1,'',0,7,0)")
    conn.close()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    base = f"http://127.0.0.1:{port}"

    def cycle():
        worker = subprocess.Popen([*command, "worker"], env=env)
        web = subprocess.Popen([*command, "web", "--port", str(port)], env=env)
        try:
            deadline = time.monotonic() + 70
            while time.monotonic() < deadline:
                if worker.poll() is not None or web.poll() is not None:
                    raise AssertionError("Service stopped unexpectedly.")
                try:
                    with urllib.request.urlopen(base + "/health/", timeout=3) as reply:
                        assert json.load(reply) == {"status": "ok"}
                    break
                except OSError:
                    time.sleep(0.5)
            else:
                raise AssertionError("Health never became ready.")
            with urllib.request.urlopen(base + "/", timeout=10) as reply:
                assert b"Sign in" in reply.read() and "/login/" in reply.url
            with urllib.request.urlopen(base + "/static/app.css", timeout=10) as reply:
                assert len(reply.read()) > 1000
        finally:
            for process in (worker, web):
                if process.poll() is None:
                    process.terminate()
                process.wait(timeout=20)

    cycle()
    backup = folder / "before.sqlite3"
    cli("backup", str(backup))
    cli("backup", str(backup), ok=False)
    cli("restore", str(backup), ok=False)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE monitor_runtime SET manuals=0")
        conn.execute(
            "INSERT INTO django_migrations(app,name,applied) VALUES('monitor','9999_future',CURRENT_TIMESTAMP)"
        )
    conn.close()
    cli("migrate", ok=False)
    env["PULSE_V2_HOME"] = str(folder / "restored")
    cli("restore", str(backup))
    cli("migrate")
    cycle()
    restored = folder / "restored" / "v2.sqlite3"
    with sqlite3.connect(restored) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("SELECT manuals FROM monitor_runtime WHERE id=1").fetchone() == (7,)
        assert conn.execute("SELECT count(*) FROM monitor_site").fetchone() == (0,)
    conn.close()
    print(
        "Two native web + worker boots, static UI, health, new-path restore, rollback marker, no-overwrite and cost guards passed."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="pulse-native-") as tmp:
        run(Path(tmp))
