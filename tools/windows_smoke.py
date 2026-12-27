"""Run only a known Pulse build from a clean directory with no development PATH."""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright


def check(source):
    with tempfile.TemporaryDirectory(prefix="Pulse clean test ") as temp:
        folder = Path(temp)
        binary = folder / "Pulse-Windows-x64.exe"
        shutil.copyfile(source, binary)
        print("SHA-256", hashlib.sha256(binary.read_bytes()).hexdigest(), flush=True)
        env = {
            key: val
            for key, val in os.environ.items()
            if not key.upper().startswith(("PYTHON", "PULSE_", "VIRTUAL_ENV", "NODE_"))
        }
        env["PATH"] = os.environ["SystemRoot"] + r"\System32"
        env["LOCALAPPDATA"] = str(folder)
        process = subprocess.Popen([binary, "--smoke-test"], cwd=folder, env=env)
        try:
            url_file = folder / "pulse-test.url.txt"
            for _ in range(480):
                if url_file.exists() and url_file.stat().st_size:
                    break
                if process.poll() is not None:
                    error = folder / "pulse-test.error.txt"
                    raise RuntimeError(error.read_text("utf8") if error.exists() else process.returncode)
                time.sleep(0.25)
            url = url_file.read_text("ascii")
            assert re.fullmatch(r"http://127\.0\.0\.1:\d+/", url)
            with urllib.request.urlopen(url + "api/health", timeout=10) as response:
                assert response.status == 200 and b"running" in response.read()
            with sync_playwright() as playwright:
                chrome = Path(os.environ["PROGRAMFILES"]) / "Google/Chrome/Application/chrome.exe"
                browser = playwright.chromium.launch(executable_path=str(chrome))
                try:
                    page = browser.new_page(reduced_motion="reduce")
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.on(
                        "request",
                        lambda r: (
                            errors.append("unexpected network request")
                            if not r.url.startswith(url)
                            else None
                        ),
                    )
                    page.set_default_timeout(22000)
                    page.goto(url + "?theme=dark")

                    def click(label):
                        page.get_by_role("button", name=label, exact=True).click()

                    def see(text):
                        page.get_by_role("heading", name=text).wait_for()

                    click("Recover demo site")
                    see("Recovery verified")
                    page.get_by_role("button", name=re.compile("^Incidents")).first.click()
                    page.get_by_text(re.compile("Resolved|Recovered")).first.wait_for()
                    page.goto(url)
                    click("Missing marker")
                    see("No revision to verify")
                    click("Outage")
                    see("Site unavailable")
                    click("Restart demo")
                    click("Skip grace period")
                    page.get_by_role("button", name="Recover demo site").wait_for()
                    page.goto(url + "welcome")
                    page.get_by_role("link", name="Download for Windows").wait_for(state="attached")
                    assert "python -m" not in page.locator("body").inner_text().lower()
                    assert not errors, errors
                    print(
                        "Packaged launcher, workspace switch, worker, incident, recovery, missing marker, outage, replay and landing passed.",
                        flush=True,
                    )
                finally:
                    browser.close()
        finally:
            (folder / "pulse-test.stop").touch()
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=10)
                raise
        assert process.returncode == 0, process.returncode
        print("Clean shutdown passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    check(parser.parse_args().binary)
