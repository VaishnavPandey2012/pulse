"""Capture deterministic Pulse 2.0 film plates using only the offline Django templates."""

import json
import mimetypes
import os
import tempfile
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import django
from django.template.loader import render_to_string
from playwright.sync_api import sync_playwright

from tools import v2_accessibility as fixtures

OUT = fixtures.ROOT / ".pulse-films-v2/ui"


def scenes():
    """Use the same shot, URL, timestamps and evidence as the public landing artwork."""
    variants = {}

    def augment(template, context, request):
        if request.path == "/sites/":
            request.path = "/"
        if request.path == "/detail/":
            corrected = deepcopy(context)
            stamp = corrected["latest"]["at"] + timedelta(minutes=2)
            latest = dict(
                corrected["latest"],
                at=stamp,
                ms=164,
                scheduled=False,
                revision=corrected["site"]["expected"],
                freshness="verified",
            )
            corrected["latest"] = corrected["site"]["latest"] = latest
            corrected["observations"].insert(0, latest)
            issue = corrected["findings"][0]
            issue["state"] = "resolved"
            issue["after"] = dict(
                issue["before"], at=stamp.isoformat(), evidence="Title: Studio", failed=False
            )
            corrected["audits"].insert(
                0, dict(kind="light", at=stamp, results={"title": issue["after"]}, version="1")
            )
            variants["updated"] = render_to_string(template, corrected, request=request)
            variants["pending"] = render_to_string(
                template, dict(context, pending=True), request=request
            )
        return render_to_string(template, context, request=request)

    with patch.object(fixtures, "render_to_string", augment):
        pages = dict(fixtures.renders())
    return {**pages, **variants}


def capture():
    pages = scenes()
    assets = {
        "/static/" + p.name: p for p in (fixtures.ROOT / "monitor/static").iterdir() if p.is_file()
    }
    failures = []

    def local(route):
        url = urlsplit(route.request.url)
        if url.scheme == "https" and url.netloc == "fixture.invalid":
            if url.path in assets:
                return route.fulfill(
                    path=assets[url.path], content_type=mimetypes.guess_type(url.path)[0]
                )
            slug = url.path.strip("/")
            if slug in pages:
                return route.fulfill(body=pages[slug], content_type="text/html; charset=utf-8")
        failures.append("Unexpected request")
        route.abort()

    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {}
    with sync_playwright() as pw:
        chrome = Path(os.getenv("PROGRAMFILES", ".")) / "Google/Chrome/Application/chrome.exe"
        browser = pw.chromium.launch(
            headless=True, executable_path=str(chrome) if chrome.is_file() else None
        )
        page = browser.new_page(
            viewport={"width": 1440, "height": 920},
            device_scale_factor=2,
            reduced_motion="reduce",
            service_workers="block",
            locale="en-GB",
            timezone_id="UTC",
        )
        page.route("**/*", local)
        page.on("pageerror", lambda exc: failures.append(type(exc).__name__))
        page.set_default_timeout(90000)

        def shot(name, slug, expected, anchor=None, offset=0):
            if page.url != f"{fixtures.ORIGIN}/{slug}/":
                page.goto(f"{fixtures.ORIGIN}/{slug}/", wait_until="load")
                page.evaluate("document.fonts.ready")
            if slug in ("detail", "updated", "pending"):
                page.locator(".plot .curve").first.wait_for()
            if anchor:
                page.locator(anchor).evaluate(
                    "(el,y)=>scrollBy({top:el.getBoundingClientRect().top-y,behavior:'instant'})",
                    offset,
                )
            else:
                page.evaluate("scrollTo({top:0,behavior:'instant'})")
            page.evaluate("() => new Promise(r => requestAnimationFrame(()=>requestAnimationFrame(r)))")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            content = page.locator("main").inner_text()
            assert all(text in content for text in expected), (name, expected)
            assert "private-user" not in content and "pulse-aaaa" not in content
            manifest[name] = page.evaluate(
                """() => Object.fromEntries([
                  'h1','.panel-head h2 a','a.button[href^="/sites/"]','.page-head a.badge',
                  '.summary','.plot','.jump a[href="#release"]','.jump a[href="#findings"]',
                  '#findings','#findings button.primary','#findings .comparison','#findings .hint',
                  '#release','#release .comparison','#release .notice','#history'
                ].flatMap(sel=>{
                  const el=document.querySelector(sel);
                  if(!el)return [];
                  const {x,y,width,height}=el.getBoundingClientRect();
                  return [[sel,[x,y,width,height].map(Math.round)]];
                }))"""
            )
            page.screenshot(path=OUT / f"{name}.png", animations="disabled")
            print(name, page.viewport_size["width"] * 2, "x 1840", flush=True)

        shot("sites", "sites", ["My sites", "View details", "Stale"])
        shot("detail", "detail", ["HTTP 200", "182 ms", "Release · Stale"])
        shot("release", "detail", ["b82f614", "a17c093"], "#release", 309)
        shot("finding", "detail", ["Missing page title", "Verify fix"], "#findings", 100)
        shot("pending", "pending", ["Recheck pending"])
        shot("verified", "updated", ["Resolved", "Studio", "Verified"], "#findings", 100)
        shot("updated", "updated", ["HTTP 200", "Release · Verified", "164 ms"])
        page.set_viewport_size({"width": 390, "height": 920})
        shot("phone", "detail", ["HTTP 200", "Release · Stale"])
        shot("phone-updated", "updated", ["HTTP 200", "Release · Verified"])
        browser.close()
    assert not failures, failures
    (OUT / "bounds.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        os.environ["PULSE_V2_HOME"] = folder
        os.environ["DJANGO_SETTINGS_MODULE"] = "monitor.settings"
        django.setup()
        capture()
