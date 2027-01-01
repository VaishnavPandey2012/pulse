"""Render synthetic states through Django, then check layout, keyboard and axe in headless Chromium.

Run npm ci inside tools/axe, then python -m tools.v2_accessibility from the source root.
These checks cover the templates. The independent browser journey exercises the HTTP service.
"""

import argparse
import mimetypes
import os
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import django
from django.template.loader import render_to_string
from django.test import RequestFactory
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
AXE = ROOT / "tools/axe/node_modules/axe-core/axe.min.js"
ORIGIN = "https://fixture.invalid"


def renders():
    at = datetime(2026, 12, 29, 9, 30, tzinfo=UTC)
    stats = dict(
        health="up", availability=100, coverage=98, eligible=49, successful=49, expected=50, gaps=1
    )
    samples = [
        dict(
            status=200,
            ms=ms,
            verdict="up",
            revision="a17c093",
            expected="b82f614",
            freshness="stale",
            runner="local",
            at=at - timedelta(minutes=i * 15),
            scheduled=True,
        )
        for i, ms in enumerate(
            [
                182,
                177,
                181,
                169,
                174,
                195,
                203,
                191,
                189,
                162,
                167,
                153,
                161,
                170,
                158,
                188,
                169,
                163,
                171,
                194,
                249,
                193,
                178,
                182,
                173,
                168,
                172,
                159,
                154,
                168,
                162,
                182,
                199,
                189,
                193,
                174,
                172,
                177,
                183,
                175,
                167,
                176,
                164,
                153,
                168,
                165,
                180,
                176,
                173,
            ]
        )
    ]
    site = dict(
        pk=42,
        host="example.invalid",
        url="https://example.invalid/work/",
        proof_method="file",
        proof_token="pulse-" + "a" * 43,
        proof_expires=at + timedelta(minutes=30),
        verified_at=at,
        expected="b82f614",
        latest=samples[0],
        stats=stats,
        next_due=at + timedelta(minutes=15),
        next_audit=at + timedelta(days=1),
        public_name="Studio",
        public_key="test-status",
    )
    evidence = dict(
        title="Missing page title",
        priority=1,
        confidence="high",
        impact="Visitors may have trouble identifying this tab.",
        fix="Add <title>Studio</title> in the page head.",
        failed=True,
        evidence="No title element.",
        at=at.isoformat(),
        retest="Deploy the change, then select Verify fix.",
    )
    issue = dict(rule="title", state="open", before=evidence)
    incident = dict(pk=7, kind="availability", opened_at=at - timedelta(days=1), closed_at=at)
    alert = dict(
        site=site, incident=incident, event="resolved", created_at=at, delivered_at=at, attempts=1
    )
    public = dict(name="Studio", health="up", last_at=at, coverage=80, incidents=[incident])
    shared = dict(accepting=True, count=0, site_limit=2, heartbeat=at)
    detail = dict(
        site=site,
        stats=stats,
        latest=samples[0],
        observations=samples,
        incidents=[incident],
        alerts=[alert],
        audits=[dict(kind="light", at=at, results={"title": evidence}, version="1")],
        findings=[issue],
        rules={"title": "Missing title"},
        public_url="/status/test-status/",
    )
    pages = {
        "register": ("auth", {"mode": "register", "accepting": True}),
        "login": ("auth", {"mode": "login"}),
        "recover": ("auth", {"mode": "recover"}),
        "recovery": ("recovery", {"code": "synthetic-code"}),
        "start": ("home", shared),
        "sites": ("home", dict(shared, sites=[site], count=1, alerts=[alert])),
        "verify": (
            "site",
            dict(
                site=dict(site, verified_at=None),
                stats={"health": "unverified"},
                proof_location="https://example.invalid/.well-known/pulse-verification.txt",
            ),
        ),
        "detail": ("site", detail),
        "monitoring": (
            "monitoring",
            dict(
                site=site,
                opt={"dns": True, "api": "https://example.invalid/health", "links": True},
                signals={"dns_now": ["8.8.8.8"], "dns_base": ["8.8.8.8"]},
                digits=[7, 8, 12, 40],
                readings=[
                    (
                        "TLS certificate",
                        {"summary": "67 days left · expires 08 Mar 2027", "failed": False},
                    ),
                    ("DNS addresses", {"summary": "Public addresses match", "failed": False}),
                    ("API endpoint", {"summary": "HTTP 200 · JSON matched", "failed": False}),
                ],
            ),
        ),
        "preview": ("status", dict(public=public, preview=True, site=site)),
        "public": ("status", dict(public=public)),
        "settings": ("settings", {}),
        "operator": ("operator", {"operator": {"Heartbeat": at, "Backlog": 0, "Quota remaining": 100}}),
        "privacy": ("privacy", {}),
    }
    for name, (template, context) in pages.items():
        request = RequestFactory().get("/" + name + "/")
        request.user = SimpleNamespace(
            username="private-user", is_authenticated=template != "auth", is_staff=name == "operator"
        )
        html = render_to_string(template + ".html", context, request=request)
        if name == "public":
            assert not any(
                x in html
                for x in (
                    "private-user",
                    "example.invalid",
                    "b82f614",
                    "/work/",
                    "pulse-aaaa",
                    "/settings/",
                    "/sites/",
                    "csrfmiddlewaretoken",
                    "/logout/",
                )
            )
        yield name, html


def verify(capture):
    output = dict(renders())
    assets = {"/static/" + p.name: p for p in (ROOT / "monitor/static").iterdir() if p.is_file()}
    problems = []

    def intercept(route):
        parsed = urlsplit(route.request.url)
        if parsed.scheme == "https" and parsed.netloc == "fixture.invalid":
            if parsed.path in assets:
                return route.fulfill(
                    path=assets[parsed.path], content_type=mimetypes.guess_type(parsed.path)[0]
                )
            if parsed.path.strip("/") in output:
                return route.fulfill(
                    body=output[parsed.path.strip("/")], content_type="text/html; charset=utf-8"
                )
        problems.append("Unexpected request")
        route.abort()

    if not AXE.exists():
        raise SystemExit("Run npm ci inside tools/axe first")
    if capture:
        capture.mkdir(parents=True, exist_ok=True)
    checks = 0
    with sync_playwright() as pw:
        chrome = Path(os.getenv("PROGRAMFILES", ".")) / "Google/Chrome/Application/chrome.exe"
        browser = pw.chromium.launch(**({"executable_path": str(chrome)} if chrome.exists() else {}))
        page = browser.new_page(reduced_motion="reduce", service_workers="block")
        page.set_default_timeout(6000)
        page.route("**/*", intercept)
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("requestfailed", lambda r: problems.append(r.failure))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
        for width in (360, 390, 768, 1440):
            page.set_viewport_size({"width": width, "height": 920})
            for name in output:
                page.goto(f"{ORIGIN}/{name}/")
                page.evaluate("document.fonts.ready")
                if page.evaluate("document.documentElement.scrollWidth > window.innerWidth"):
                    problems.append(f"{name} at {width} overflows")
                page.keyboard.press("Tab")
                assert page.locator("a.skip:focus-visible").count() == 1, (name, width)
                page.keyboard.press("Enter")
                assert page.locator("#main:focus").count() == 1, (name, width)
                page.evaluate("window.scrollTo(0, 0)")
                if capture and name in ("register", "login", "detail", "start", "public", "monitoring"):
                    page.screenshot(path=capture / f"{name}-{width}.png")
                if name == "register":
                    page.keyboard.press("Tab")
                    assert page.locator("input[name=username]:focus-visible").count() == 1
                if name == "detail":
                    page.locator("details").evaluate_all(
                        "nodes => nodes.forEach(node => node.open = true)"
                    )
                page.add_script_tag(path=str(AXE))
                violations = page.evaluate("""async () => (await axe.run(document)).violations.map(
                    v => [v.id, v.nodes.map(n => n.target.join(' ')).slice(0, 4)]
                )""")
                problems += [f"{name} {width} {rule} {targets}" for rule, targets in violations]
                checks += 1
        print(
            f"Chromium {browser.version}, axe-core {page.evaluate('axe.version')}: "
            f"{checks} page/width checks, {len(problems)} problems"
        )
        browser.close()
    if problems:
        raise SystemExit("\n".join(sorted(set(problems))))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path, help="Optional synthetic viewport screenshots")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        os.environ["PULSE_V2_HOME"] = temp
        os.environ["DJANGO_SETTINGS_MODULE"] = "monitor.settings"
        django.setup()
        verify(args.capture)


if __name__ == "__main__":
    main()
