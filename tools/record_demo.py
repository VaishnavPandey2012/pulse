"""Record a silent 55-second walkthrough of the running, isolated Pulse UI."""

import argparse
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from pulse.server import WEB, OwnerServer
from pulse.service import Service
from pulse.store import Store
from pulse.worker import Worker

SHOTS = [
    (0, "Deploy", "The deployment succeeded. Did the site update?"),
    (6, "Compare", "HTTP 200. Expected b82f614. Served a17c093."),
    (14, "Wait", "Give the new build time to reach visitors."),
    (21, "Detect", "Two mismatches after grace opened one incident."),
    (30, "Inspect", "The timeline records what the server actually returned."),
    (38, "Recover", "Two matching checks confirmed recovery."),
    (48, "Verify", "No marker? The page is reachable, but its revision is unknown."),
]
DURATION = 55
SIZE = {"width": 1536, "height": 864}
# This overlay only provides captions and pointer highlighting for the recording.
OVERLAY = """() => {
  const el=document.createElement('aside');
  el.id='walkthrough';
  el.innerHTML='<i></i><strong></strong><span></span><code>python -m pulse demo</code><b></b>';
  document.body.append(el);
  const style=document.createElement('style');
  style.textContent=`
  #walkthrough{z-index:99998;pointer-events:none;position:fixed;left:0;right:0;bottom:0;background:#0c1626;color:white;display:grid;align-items:center;grid-template-columns:215px 1fr 265px;gap:24px;padding:0 50px;height:96px;box-shadow:0 -10px 50px #1e1b1914}
  #walkthrough strong{color:#9accff;text-transform:uppercase;letter-spacing:1.5px;font-size:15px}
  #walkthrough span{font-size:24px;font-weight:560;letter-spacing:-.55px;line-height:1.28}
  #walkthrough code{color:#e0efff;font:500 17px 'IBM Plex Mono',monospace;background:#172e4a;padding:12px 16px;border-radius:8px;text-align:center}
  #walkthrough i{position:absolute;top:0;left:0;background:#83bfff;height:4px;transition:width .35s}
  #walkthrough b{position:fixed;left:0;top:0;box-sizing:border-box;border-radius:50%;width:26px;height:26px;border:2px solid #83bfff;background:#3895ff30;box-shadow:0 0 0 4px #ffffffaa;transition:transform .5s ease,opacity .2s;opacity:0}
  #walkthrough b::after{content:'';position:absolute;inset:7px;background:#2586ef;border-radius:50%}
  `;
  document.head.append(style);
}"""


def record(folder: Path) -> tuple[Path, float]:
    store = Store(folder / "fixture.db")
    app = Service(store, [])
    app.demo("start")
    server = OwnerServer(app, 0)
    worker = Worker(app)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    worker.start()
    try:
        with sync_playwright() as pw:
            chrome = Path(os.getenv("PROGRAMFILES", ".")) / "Google/Chrome/Application/chrome.exe"
            browser = pw.chromium.launch(**({"executable_path": str(chrome)} if chrome.exists() else {}))
            ctx = browser.new_context(
                viewport=SIZE,
                record_video_dir=folder,
                record_video_size=SIZE,
                timezone_id="Asia/Kolkata",
            )
            page = ctx.new_page()
            start = time.monotonic()
            page.set_default_timeout(5000)
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith(server.url + "/")
                    else route.abort()
                ),
            )
            page.goto(server.url + "/?theme=dark", wait_until="networkidle")
            page.get_by_role("heading", name="Allow for propagation").wait_for()
            page.evaluate("document.fonts.ready")
            page.evaluate(OVERLAY)

            def caption(index):
                _, stage, text = SHOTS[index]
                page.evaluate(
                    """([stage,text,n])=>{
                    const bar=document.getElementById('walkthrough')
                    bar.querySelector('strong').textContent='0'+n+'   /   '+stage
                    bar.querySelector('span').textContent=text
                    bar.querySelector('i').style.width=(n/7*100)+'%'
                    bar.querySelector('b').style.opacity='0'
                }""",
                    [stage, text, index + 1],
                )

            def button(name):
                return page.get_by_role("button", name=name, exact=True)

            def point(target):
                rect = target.first.bounding_box()
                assert rect, "Recording target not visible"
                x = rect["x"] + rect["width"] * 0.76
                y = rect["y"] + rect["height"] * 0.53
                page.mouse.move(x, y)
                page.evaluate(
                    """([x,y])=>{
                    const pointer=document.querySelector('#walkthrough b')
                    pointer.style.transform='translate('+(x-13)+'px,'+(y-13)+'px)'
                    pointer.style.opacity='1'
                }""",
                    [x, y],
                )

            def scroll(top):
                page.evaluate(
                    """y=>{
                    document.querySelector('#walkthrough b').style.opacity='0'
                    window.scrollTo({top:y,behavior:'smooth'})
                }""",
                    top,
                )

            caption(0)
            page.wait_for_timeout(900)
            zero = time.monotonic()

            def at(second):
                wait = zero + second - time.monotonic()
                if wait > 0:
                    page.wait_for_timeout(wait * 1000)

            at(2)
            point(page.get_by_text("Deployment succeeded", exact=True))
            at(6)
            caption(1)
            point(page.get_by_text("b82f614", exact=True))
            at(8.5)
            point(page.get_by_text("a17c093", exact=True))
            at(11)
            point(page.get_by_text("HTTP 200", exact=False))
            at(14)
            caption(2)
            at(17)
            point(button("Skip grace period"))
            at(20)
            button("Skip grace period").click()
            button("Recover demo site").wait_for()
            at(21)
            caption(3)
            at(23)
            scroll(245)
            at(24)
            point(page.locator("details.incident-row summary"))
            at(27)
            page.locator("details.incident-row summary").click()
            page.locator("details.incident-row ol").wait_for()
            at(30)
            caption(4)
            at(33.5)
            scroll(0)
            at(35)
            point(button("Recover demo site"))
            at(37)
            button("Recover demo site").click()
            page.get_by_role("heading", name="Recovery verified").wait_for()
            at(38)
            caption(5)
            at(41)
            scroll(350)
            detail = page.locator("details.incident-row")
            if not detail.evaluate("el=>el.open"):
                detail.locator("summary").click()
            page.get_by_text("Recovered.", exact=False).first.wait_for()
            at(45.5)
            scroll(0)
            at(46.5)
            point(button("Missing marker"))
            at(47.5)
            button("Missing marker").click()
            page.get_by_role("heading", name="No revision to verify").wait_for()
            at(48)
            caption(6)
            at(57)
            video = page.video
            assert video and len(store.export()["incidents"]) == 1
            assert store.export()["incidents"][0]["closed_at"]
            ctx.close()
            file = video.path()
            browser.close()
            return file, zero - start
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
        worker.close()
        store.close()


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--ffmpeg", default="ffmpeg")
    args.add_argument("--out", type=Path, default=Path("dist/pulse-walkthrough.mp4"))
    config = args.parse_args()
    config.out.parent.mkdir(parents=True, exist_ok=True)
    assert (WEB / "index.html").is_file()
    with tempfile.TemporaryDirectory() as folder:
        raw, offset = record(Path(folder))
        subprocess.run(
            [
                config.ffmpeg,
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(raw),
                "-ss",
                str(offset),
                "-t",
                str(DURATION),
                "-vf",
                "fps=24,tpad=stop_mode=clone:stop_duration=2",
                "-an",
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-preset",
                "veryfast",
                "-crf",
                "16",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "-map_metadata",
                "-1",
                str(config.out),
            ],
            check=True,
        )
    cues = ["WEBVTT", ""]
    for index, (second, _, caption) in enumerate(SHOTS):
        end = SHOTS[index + 1][0] if index + 1 < len(SHOTS) else DURATION
        cues.extend([f"00:00:{second:02d}.000 --> 00:00:{end:02d}.000", caption, ""])
    config.out.with_suffix(".vtt").write_text("\n".join(cues), encoding="utf8", newline="\n")
    print("Recorded simulated dashboard walkthrough with seven captions.")


if __name__ == "__main__":
    main()
