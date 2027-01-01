"""Headless static portfolio checks. No probe, account, mutation or live monitor."""

import argparse
import os
import threading
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from tools.preview import preview_server

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://vaishnavpandey.dev"
ASSET = "/downloads/Pulse-2.1-Windows-x64.exe"
RELEASE = "https://github.com/VaishnavPandey2012/pulse/releases/tag/v0.2.1-alpha.1"
SHOT = "/pulse/media/pulse-v2-dashboard.png"


def fits(page):
    page.evaluate("document.fonts.ready")
    width = page.evaluate("document.documentElement.scrollWidth - innerWidth")
    assert width <= 1, f"Horizontal overflow of {width}px"


def open_page(page, url):
    response = page.goto(url, wait_until="domcontentloaded")
    if response:
        assert response.status == 200, f"Page HTTP {response.status}"
    location = urlsplit(page.url)
    assert location.hostname == urlsplit(url).hostname and location.path == urlsplit(url).path


def section(page, fragment):
    page.wait_for_function(
        """id => {
          const rect = document.getElementById(id)?.getBoundingClientRect();
          return rect && rect.top >= -5 && rect.top < innerHeight / 2 && rect.bottom > 0;
        }""",
        arg=fragment,
    )
    fits(page)


def image_ready(locator):
    locator.scroll_into_view_if_needed()
    locator.evaluate("img => img.decode()")
    assert locator.evaluate("img => !!img.alt && img.complete && img.naturalWidth > 320")


def check_portfolio(page, origin):
    open_page(page, origin + "/")
    feature = page.locator("#pulse-feature")
    feature.wait_for()
    assert "2.1" in feature.inner_text()
    links = feature.locator("a[href]").evaluate_all("links => links.map(a => a.href)")
    for path in ("/pulse/", "/pulse/#demo", ASSET):
        assert origin + path in links, f"Missing portfolio link to {path}"
    for name in ("pulse-v2-dashboard.png", "pulse-v2-phone.png"):
        image_ready(feature.locator(f'img[src$="{name}"]'))
    feature.locator(".pulse-frame").evaluate("img => img.decode()")
    feature.evaluate("el => el.scrollIntoView({behavior:'instant',block:'center'})")
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(400)
    fits(page)


def check_release(page, origin):
    expect(page.locator('link[rel="canonical"]')).to_have_attribute("href", ORIGIN + "/pulse/")
    links = page.locator("a[href]").evaluate_all("links => links.map(a => a.href)")
    assert RELEASE in links, "Missing GitHub release link"
    for suffix in ("", ".sha256"):
        expected = ASSET + suffix
        assert any(site + expected in links for site in (origin, ORIGIN)), f"Missing {expected}"
    setup = page.locator("#setup")
    href = setup.locator('a[href$=".exe"]').first.evaluate("a => a.href")
    assert href in (origin + ASSET, ORIGIN + ASSET), "Default download must be the tested v2 EXE"
    assert "unsigned" in setup.inner_text().lower()
    assert "2.1" in page.locator("body").inner_text()
    shot = page.locator("#overview .device-screen")
    image_ready(shot)
    assert urlsplit(shot.evaluate("img => img.src")).path == SHOT
    assert page.locator(".tour-screen img").get_attribute("src") == "./media/pulse-v2-dashboard.png"
    assert setup.locator('a[href$="Pulse-Connect-Windows-x64.exe"]').count() == 1
    assert setup.locator('a[href$="Pulse-2.0-Windows-x64.exe"]').count() == 1
    assert "Linux" in setup.inner_text() and "macOS" in setup.inner_text()
    page.wait_for_function("getComputedStyle(document.querySelector('.hero-inner')).opacity==='1'")
    fits(page)


def verify_media(movie, name, count, target):
    assert movie.evaluate(
        """async (v, [name, count, target]) => {
        const track = v.querySelector("track");
        if (!track.src.endsWith("/pulse-v2-"+name+".vtt") || !v.poster.endsWith("/pulse-v2-"+name+".jpg")) return false;
        track.track.mode = "hidden";
        if (track.readyState !== 2) await new Promise((ok, no) => {
            track.addEventListener("load", ok, {once:true});
            track.addEventListener("error", no, {once:true});
        });
        await new Promise((ok,no) => {
            v.addEventListener("seeked",ok,{once:true});
            v.addEventListener("error",no,{once:true});
            v.currentTime = target;
        });
        return track.track.cues.length === count && v.videoWidth===1920 && v.videoHeight===1080 &&
            Math.abs(v.currentTime-target)<1 && track.track.activeCues.length>0;
    }""",
        [name, count, target],
    )


def check_intro(page, url):
    open_page(page, url)
    movie = page.locator("#intro video")
    page.wait_for_function("document.querySelector('#intro video')?.currentTime > 0.1")
    assert movie.evaluate("v => v.muted && v.playsInline && Math.abs(v.duration - 45) < 0.2")
    assert movie.evaluate("v => v.currentSrc.endsWith('/pulse-v2-intro.mp4')")
    fits(page)
    page.get_by_role("button", name="Pause intro", exact=True).click()
    assert movie.evaluate("v => v.paused")
    page.locator(".intro-continue").click()
    section(page, "overview")
    assert movie.evaluate("v => v.paused")
    page.locator("#overview .film-btn").click()
    dialog = page.locator("dialog[open]")
    dialog.wait_for()
    page.wait_for_function("document.querySelector('dialog[open] video')?.currentTime > 0")
    assert dialog.locator("video").evaluate(
        "v => Math.abs(v.duration - 45) < 0.2 && v.currentSrc.endsWith('/pulse-v2-launch.mp4')"
    )
    verify_media(dialog.locator("video"), "launch", 13, 34)
    page.keyboard.press("Escape")
    dialog.wait_for(state="hidden")
    assert not page.locator("dialog[open]").count()
    fits(page)


def check_demo(page):
    demo = page.locator("#demo")
    expect(demo).to_contain_text("HTTP 200")
    expect(demo.locator("code")).to_have_text(["b82f614", "a17c093"])
    demo.get_by_role("button", name="Skip grace period").click()
    expect(demo).to_contain_text("Incident open")
    demo.get_by_role("button", name="Serve the new revision").click()
    expect(demo).to_contain_text("Recovery verified")
    expect(demo.locator("code")).to_have_text(["b82f614", "b82f614"])
    demo.get_by_role("button", name="Restart demo").click()
    expect(demo.locator("code")).to_have_text(["b82f614", "a17c093"])
    fits(page)


def verify(browser, origin, live, width, height, captures):
    url = origin + "/pulse/"
    errors = []
    videos = []
    context = browser.new_context(viewport={"width": width, "height": height}, service_workers="block")
    context.set_default_timeout(45000 if live else 20000)

    def check_request(request):
        parsed = urlsplit(request.url)
        if parsed.path.startswith(("/api/", "/pulse/api/")) or parsed.port in (8765, 8790):
            errors.append("Owner API request")
        if parsed.path.endswith(".mp4"):
            videos.append(parsed.path)

    def check_response(response):
        if response.url.startswith(origin + "/pulse/") and response.status >= 400:
            errors.append(f"Pulse resource returned {response.status}")

    if not live:
        # No external traffic during local verification, even from unrelated portfolio features.
        context.route(
            "**/*",
            lambda route: (
                route.continue_() if route.request.url.startswith(origin + "/") else route.abort()
            ),
        )
    context.on("request", check_request)
    context.on("response", check_response)
    context.on("page", lambda page: page.on("pageerror", lambda e: errors.append(type(e).__name__)))

    def capture(page, label):
        if captures:
            captures.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=captures / f"{label}-{width}.png")

    try:
        page = context.new_page()
        check_portfolio(page, origin)
        capture(page, "portfolio")
        check_intro(page, url)
        check_release(page, origin)
        capture(page, "dashboard")
        page.locator(".tour-controls").get_by_role("button", name="Release marker").click()
        active = page.locator(".tour-item.active")
        expect(active).to_contain_text("Compare the revision")
        page.wait_for_function(
            "document.querySelector('.tour-screen img').style.transform.includes('scale(2.4)')"
        )
        page.locator("#explore").evaluate("el => el.scrollIntoView({behavior:'instant',block:'center'})")
        page.wait_for_timeout(1100)
        capture(page, "tour")
        walk = page.get_by_role("button", name="Watch the walkthrough", exact=True)
        walk.evaluate("b=>b.scrollIntoView({behavior:'instant', block:'center'})")
        walk.click()
        page.locator("dialog[open] video").wait_for(state="visible")
        try:
            page.wait_for_function("document.querySelector('dialog[open] video')?.currentTime>0")
        except Exception:
            print(
                page.locator("dialog[open] video").evaluate(
                    "v=>[v.paused,v.error?.message,v.networkState,v.readyState,v.duration,v.currentTime,v.currentSrc]"
                ),
                flush=True,
            )
            raise
        movie = page.locator("dialog[open] video")
        assert movie.evaluate(
            "v => v.currentSrc.endsWith('/pulse-v2-walkthrough.mp4') && Math.abs(v.duration-55)<0.2"
        )
        verify_media(movie, "walkthrough", 7, 47)
        page.keyboard.press("Escape")
        page.locator("dialog").wait_for(state="detached")
        page.close()
        for fragment in ("overview", "demo", "setup"):
            page = context.new_page()
            videos.clear()
            open_page(page, url + "#" + fragment)
            section(page, fragment)
            if fragment == "demo":
                check_demo(page)
            elif fragment == "setup":
                capture(page, "download")
            assert not videos, f"Auto-loaded a film on #{fragment}"
            page.close()
        page = context.new_page()
        page.emulate_media(reduced_motion="reduce")
        videos.clear()
        open_page(page, url)
        page.locator("#intro video").wait_for(state="attached")
        fits(page)
        assert not videos and page.locator("#intro video").evaluate("v => v.paused")
        page.get_by_role("button", name="Play intro", exact=True).click()
        page.wait_for_function("document.querySelector('#intro video')?.currentTime > 0.1")
        assert not errors, errors
        print(
            f"{width}px: homepage, playback, overlay, release, screenshot, fragments, demo and reduced motion passed, zero API calls",
            flush=True,
        )
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--live", action="store_true", help="Read the approved portfolio once")
    target.add_argument("--folder", type=Path, default=ROOT / ".pulse-site/dist")
    parser.add_argument("--captures", type=Path)
    args = parser.parse_args()
    with ExitStack() as stack:
        origin = ORIGIN
        if not args.live:
            server = stack.enter_context(preview_server(args.folder.resolve(), 0))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            origin = f"http://127.0.0.1:{server.server_port}"
        pw = stack.enter_context(sync_playwright())
        chrome = Path(os.getenv("PROGRAMFILES", ".")) / "Google/Chrome/Application/chrome.exe"
        browser = pw.chromium.launch(
            headless=True,
            executable_path=str(chrome) if chrome.is_file() else None,
            args=["--autoplay-policy=user-gesture-required"],
        )
        stack.callback(browser.close)
        for width, height in ((1440, 900), (390, 844)):
            verify(browser, origin, args.live, width, height, args.captures)


if __name__ == "__main__":
    main()
