"""Real loopback HTTP and persistent worker, with only the remote TLS socket replaced by a fixture."""

import argparse
import json
import os
import secrets
import socket
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright

HOST = "portfolio.example.org"


class Origin:
    token = ""
    fixed = False

    def connect(self, host, secure, deadline):
        assert host == HOST and secure
        client, server = socket.socketpair()

        def respond():
            with server:
                server.settimeout(8)
                data = b""
                while b"\r\n\r\n" not in data:
                    more = server.recv(4096)
                    if not more:
                        return
                    data += more
                assert b"Cookie:" not in data and b"Authorization:" not in data
                path = data.split()[1]
                if path == b"/.well-known/pulse-verification.txt":
                    payload = self.token.encode()
                else:
                    assert path == b"/work/"
                    title = "<title>Studio garden</title>" if self.fixed else ""
                    revision = "b82f614" if self.fixed else "a17c093"
                    payload = (
                        f'<!doctype html><html><head>{title}<meta name="pulse-revision" content="{revision}">'
                        '<meta name="viewport" content="width=device-width"><meta name="description" content="A portfolio">'
                        "</head><body>Garden</body></html>"
                    ).encode()
                server.sendall(
                    f"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: {len(payload)}\r\n\r\n".encode()
                    + payload
                )

        threading.Thread(target=respond, daemon=True).start()
        return client


def wait_for(predicate, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.2)
    raise AssertionError(f"Timeout at {predicate.__code__.co_firstlineno}")


def run(folder, output, width):
    import django
    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application
    from django.db import connections
    from waitress import create_server

    os.environ.update(
        DJANGO_SETTINGS_MODULE="monitor.settings",
        PULSE_V2_HOME=str(folder),
        PULSE_V2_INTERVAL="4",
        PULSE_V2_AUDIT_INTERVAL="13",
        PULSE_V2_SMTP="off",
        PULSE_V2_SIGNUPS="yes",
        PULSE_V2_AUDITS="yes",
        PULSE_V2_HTTPS_HOST="",
    )
    django.setup()
    from django.conf import settings
    from django.contrib.auth.models import User

    from monitor import worker
    from monitor.models import Alert, Audit, Finding, Incident, Job, Observation
    from pulse import probe

    assert settings.HOME == folder.resolve()
    call_command("migrate", verbosity=0)
    service = create_server(get_wsgi_application(), host="127.0.0.1", port=0)
    base = f"http://127.0.0.1:{service.effective_port}"
    web = threading.Thread(target=service.run, daemon=True)
    web.start()
    origin = Origin()
    stop = threading.Event()
    errors = []

    def loop():
        try:
            while not stop.wait(0.3):
                worker.tick()
        except Exception as exc:
            errors.append(type(exc).__name__)
            raise
        finally:
            connections.close_all()

    scheduler = threading.Thread(target=loop, daemon=True)
    report = {"viewport": width, "fixture": "socket pair, no public traffic"}
    try:
        with (
            patch.object(probe, "_connect", origin.connect),
            sync_playwright() as pw,
            ThreadPoolExecutor(1) as pool,
        ):
            scheduler.start()

            def read(query):
                def inspect():
                    try:
                        return query()
                    finally:
                        connections.close_all()

                return pool.submit(inspect).result(timeout=20)

            def await_record(query):
                wait_for(lambda: read(query))

            def browser_page():
                browser = pw.chromium.launch(headless=True)
                page = browser.new_page(
                    viewport={"width": width, "height": 860}, reduced_motion="reduce"
                )
                page.set_default_timeout(45000)
                page.on(
                    "response",
                    lambda res: (
                        print(res.request.method, res.url.split("?")[0], res.status, flush=True)
                        if res.request.resource_type == "document" and "/status/" not in res.url
                        else None
                    ),
                )
                page.on("pageerror", lambda e: errors.append(str(e)[:120]))
                page.on("console", lambda m: errors.append(m.text[:100]) if m.type == "error" else None)
                page.on(
                    "requestfailed",
                    lambda req: (
                        errors.append(req.failure) if req.failure != "net::ERR_ABORTED" else None
                    ),
                )
                return browser, page

            def click(name):
                page.get_by_role("button", name=name, exact=True).click()

            def shot(name):
                page.evaluate("document.fonts.ready")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if output:
                    output.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(output / f"{name}-{width}.png"), full_page=True)

            browser, page = browser_page()
            page.goto(base + "/register/")
            password = secrets.token_urlsafe(20)

            def credentials():
                page.get_by_label("Username").fill("studio")
                page.locator("[name=password]").fill(password)

            credentials()
            click("Create account")
            page.get_by_text("Continue to my sites").click()
            page.get_by_label("Website URL").fill(f"https://{HOST}/work/")
            page.get_by_label("Expected revision").fill("b82f614")
            click("Continue to verification")
            origin.token = page.locator(".copy code").last.inner_text()
            assert origin.token.startswith("pulse-")
            click("Verify ownership")
            detail = page.url
            await_record(lambda: Finding.objects.filter(rule="title", state="open").exists())
            page.reload()
            assert "Missing page title" in page.inner_text("body")
            assert "Stale" in page.inner_text("body")
            shot("before")
            browser.close()
            from django.utils.timezone import now

            closed = now()
            await_record(lambda: Observation.objects.filter(scheduled=True, at__gt=closed).count() >= 2)
            await_record(lambda: Job.objects.filter(kind="audit", done_at__isnull=False).exists())
            assert read(lambda: Incident.objects.filter(kind="release", closed_at=None).count()) == 1
            report["browser_closed_utc"] = closed.isoformat()
            report["slots"] = read(
                lambda: [
                    (o.job_id, o.job.slot.isoformat(), o.at.isoformat(), o.freshness)
                    for o in Observation.objects.filter(scheduled=True, at__gt=closed).order_by("at")[:2]
                ]
            )
            report["audit_utc"] = read(
                lambda: Job.objects.filter(kind="audit").first().done_at.isoformat()
            )
            browser, page = browser_page()
            page.goto(base + "/login/")
            credentials()
            click("Sign in")
            page.goto(detail)
            origin.fixed = True
            click("Verify fix")
            await_record(lambda: Finding.objects.filter(rule="title", state="resolved").exists())
            await_record(
                lambda: Incident.objects.filter(kind="release", closed_at__isnull=False).exists()
            )
            await_record(lambda: Alert.objects.filter(delivered_at__isnull=False).count() == 2)
            page.reload()
            title = read(lambda: Finding.objects.get(rule="title"))
            assert page.locator(".plot .curve").count() >= 1
            page.locator(".plot svg").hover()
            assert " · " in page.locator(".plot .readout").inner_text()
            page.mouse.move(0, 0)
            report["title"] = [(entry["at"], entry["evidence"]) for entry in (title.before, title.after)]
            assert "Studio garden" in page.inner_text("#findings")
            assert read(lambda: Alert.objects.count()) == 2
            report["delivered_alerts"] = 2
            shot("after")
            page.get_by_label("Service name").fill("Studio garden")
            click("Preview status page")
            click("Publish status")
            link = page.get_by_text("View published page", exact=False).get_attribute("href")
            guest = browser.new_page()
            assert guest.goto(base + link).status == 200
            body = guest.inner_text("body")
            assert "Studio garden" in body and all(
                s not in body for s in (HOST, "b82f614", "/work/", origin.token)
            )
            click("Revoke page")
            assert guest.goto(base + link).status == 404
            assert page.request.get(base + "/export/").json()["sites"][0]["observation"]
            page.goto(base + "/settings/")
            page.locator("summary").filter(has_text="Delete account").click()
            page.get_by_label("Confirm password").fill(password)
            page.get_by_role("checkbox").check()
            click("Delete permanently")
            assert read(lambda: not User.objects.exists() and not Audit.objects.exists())
            browser.close()
            assert not errors, errors[:3]
            print(json.dumps(report, indent=2))
    finally:
        stop.set()
        if scheduler.ident:
            scheduler.join(10)
        service.close()
        connections.close_all()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--width", type=int, default=1440)
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp), opts.screenshots, opts.width)
