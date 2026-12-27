"""Test the production UI against a real temporary API and isolated probe transport."""

import argparse
import os
import re
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from pulse import probe
from pulse.server import WEB, OwnerServer
from pulse.service import Service
from pulse.store import Store
from pulse.worker import Worker


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", action="store_true")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    assert (WEB / "index.html").is_file(), "Build web/ first"
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        store = Store(Path(folder) / "demo.db")
        app = Service(store, ["example.org"])
        app.demo("advance")
        server = OwnerServer(app, 0)
        worker = Worker(app)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        worker.start()
        real_check = probe.check

        def local(url, expected, **opts):
            if url == probe.DEMO_URL:
                return real_check(url, expected, **opts)
            assert url == "https://example.org/docs/"
            return real_check(probe.DEMO_URL, expected, fixture="match") | {"final_url": url}

        try:
            chrome = Path(os.getenv("PROGRAMFILES", ".")) / "Google/Chrome/Application/chrome.exe"
            browser = pw.chromium.launch(**({"executable_path": str(chrome)} if chrome.exists() else {}))
            with patch("pulse.service.probe.check", side_effect=local):
                for width, height in [(1440, 1024), (390, 844)]:
                    page = browser.new_page(
                        viewport={"width": width, "height": height},
                        timezone_id="Asia/Kolkata",
                        reduced_motion="reduce",
                    )
                    page.set_default_timeout(6500)
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.on(
                        "response",
                        lambda r: (
                            errors.append(str(r.status) + " " + r.url) if r.status >= 400 else None
                        ),
                    )
                    page.route(
                        "**/*",
                        lambda route: (
                            route.continue_()
                            if route.request.url.startswith(server.url + "/")
                            else route.abort()
                        ),
                    )
                    page.goto(server.url + "/", wait_until="networkidle")

                    def btn(name):
                        return page.get_by_role("button", name=name, exact=True)

                    def shot(label):
                        page.evaluate("document.fonts.ready")
                        if args.preview or args.screenshots:
                            root = Path(".pulse-preview") if args.preview else Path("docs/screenshots")
                            root.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=root / f"{label}-{width}.png", full_page=True)
                            if label == "dashboard" and width == 1440 and args.screenshots:
                                page.screenshot(path="web/public/screenshots/dashboard.png")
                        overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                        print(f"{width} {label}: overflow={overflow}, errors={errors}", flush=True)
                        if not args.preview:
                            assert not errors and overflow <= 1

                    shot("dashboard")
                    if args.preview:
                        print(page.locator("body").inner_text()[:700])
                        page.close()
                        continue
                    btn("Recover demo site").focus()
                    page.keyboard.press("Enter")
                    page.get_by_role("heading", name="Recovery verified").wait_for()
                    page.get_by_role("button", name=re.compile("^Incidents")).first.click()
                    page.get_by_text(re.compile("Resolved|Recovered")).first.wait_for()
                    page.locator("details.incident-row summary").first.click()
                    page.get_by_text(re.compile("Recovered.*HTTP 200")).first.wait_for()
                    shot("recovery")
                    page.goto(server.url + "/", wait_until="networkidle")
                    btn("Missing marker").click()
                    page.get_by_role("heading", name="No revision to verify").wait_for()
                    btn("Outage").click()
                    page.get_by_role("heading", name="Site unavailable").wait_for()
                    btn("Monitor options").click()
                    btn("Pause checks").click()
                    btn("Resume checks").click()
                    btn("Restart demo").click()
                    btn("Skip grace period").click()
                    btn("Recover demo site").wait_for()
                    btn("Add monitor").focus()
                    page.keyboard.press("Enter")
                    dialog = page.get_by_role("dialog")
                    dialog.get_by_label("Monitor name").fill("Fixture docs")
                    page.keyboard.press("Tab")
                    assert page.get_by_label("Public URL").evaluate("el=>el===document.activeElement")
                    page.keyboard.type("https://example.org/docs/")
                    dialog.get_by_label("Expected revision").fill("b82f614")
                    btn("Continue").click()
                    dialog.get_by_role("checkbox").check()
                    dialog.get_by_role("button", name="Add monitor").click()
                    page.get_by_role("heading", name="Fixture docs").wait_for()
                    page.get_by_text("Verified", exact=True).first.wait_for()
                    page.goto(server.url + "/status", wait_until="networkidle")
                    page.get_by_text("Fixture docs").first.wait_for()
                    assert "example.org" not in page.locator("body").inner_text()
                    page.goto(server.url + "/welcome", wait_until="networkidle")
                    shot("landing")
                    btn("Skip grace period").click()
                    btn("Serve the new revision").click()
                    page.get_by_text("Recovery verified", exact=True).first.wait_for()
                    btn("Restart demo").click()
                    btn("Skip grace period").wait_for()
                    page.goto(server.url + "/", wait_until="networkidle")
                    page.context.set_offline(True)
                    page.get_by_text(re.compile("Current status is unknown")).first.wait_for(
                        timeout=18000
                    )
                    page.context.set_offline(False)
                    btn("Retry").click()
                    btn("Worker online").wait_for()
                    page.close()
                    for monitor in store.export()["monitors"]:
                        if not store.get(monitor["id"])["demo"]:
                            app.delete(monitor["id"])
            browser.close()
        finally:
            server.shutdown()
            thread.join()
            server.server_close()
            worker.close()
            store.close()


if __name__ == "__main__":
    main()
