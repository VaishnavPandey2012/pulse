"""Run the bundled Lighthouse engine with a fresh, isolated Chrome profile."""

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from .inspection import rule

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))


def browser():
    if sys.platform == "win32":
        for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            for path in (
                "Google/Chrome/Application/chrome.exe",
                "Microsoft/Edge/Application/msedge.exe",
            ):
                if os.getenv(var) and (p := Path(os.environ[var]) / path).is_file():
                    return str(p)
    elif sys.platform == "darwin":
        for name in ("Google Chrome", "Microsoft Edge", "Chromium"):
            if (p := Path(f"/Applications/{name}.app/Contents/MacOS/{name}")).is_file():
                return str(p)
    else:
        for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            if found := shutil.which(name):
                return found
    return None


def encode(data):
    return base64.b64encode(data).decode("ascii")


def run(site, html, assets):
    chrome = browser()
    if not chrome:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="pulse-lab-", ignore_cleanup_errors=True) as tmp:
            folder = Path(tmp)
            script = ROOT / "tools/lab/inspect.mjs"
            node = shutil.which("node")
            if (ROOT / "lab.zip").is_file():
                with zipfile.ZipFile(ROOT / "lab.zip") as archive:
                    archive.extractall(folder)
                script = folder / "inspect.mjs"
                node = str(ROOT / ("node.exe" if os.name == "nt" else "node"))
            if not node:
                return None
            payload = {
                "url": site.url,
                "html": html,
                "baseline": encode(site.baseline),
                "assets": {k: [m, encode(data)] for k, (m, data) in assets.items()},
            }
            env = {
                key: value
                for key, value in os.environ.items()
                if key.upper()
                in {
                    "PATH",
                    "USERPROFILE",
                    "TMP",
                    "TEMP",
                    "TMPDIR",
                    "SYSTEMROOT",
                    "LOCALAPPDATA",
                    "PROGRAMFILES",
                    "PROGRAMFILES(X86)",
                    "HOME",
                    "WINDIR",
                    "SYSTEMDRIVE",
                    "LANG",
                    "DISPLAY",
                    "XDG_RUNTIME_DIR",
                    "APPDATA",
                }
            }
            result = subprocess.run(
                [node, str(script), chrome],
                input=json.dumps(payload).encode(),
                env=env,
                cwd=folder,
                capture_output=True,
                timeout=175,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if result.returncode or len(result.stdout) > 4500000:
                return None
            data = json.loads(result.stdout)
            png = base64.b64decode(data["png"], validate=True)
            if not png.startswith(b"\x89PNG\r\n\x1a\n") or len(png) > 3200000:
                return None
            m = data["metrics"]
            diff = data["change"]
            m["change"] = diff
            rules = {
                "visual": rule(
                    "visual",
                    None if diff is None else diff >= 2,
                    "Baseline recorded at 1200 × 768"
                    if diff is None
                    else f"{diff}% of pixels changed · threshold 2%",
                ),
                "lab": rule(
                    "lab",
                    m["performance"] < 70,
                    f"Performance {m['performance']}/100 · LCP {m['lcp']} ms · isolated mobile replay",
                ),
                "axe": rule(
                    "axe",
                    bool(m["violations"]) if m["accessibility"] is not None else None,
                    f"Accessibility {m['accessibility']}/100 · "
                    + (", ".join(m["violations"]) or "No failed automated checks"),
                ),
            }
            return {"metrics": m, "png": png, "rules": rules}
    except (ValueError, KeyError, TypeError, subprocess.SubprocessError, OSError, zipfile.BadZipFile):
        return None
