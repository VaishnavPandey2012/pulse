"""Build the single-file Windows x64 release from the production dashboard."""

import platform
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]


def build():
    if sys.platform != "win32" or platform.machine().upper() not in ("AMD64", "X86_64"):
        raise SystemExit("Build on Windows x64.")
    web = ROOT / "web/dist"
    if not (web / "index.html").is_file() or not (web / "THIRD_PARTY.txt").is_file():
        raise SystemExit("Build the production web client first.")
    work = ROOT / "build/windows"
    work.mkdir(parents=True, exist_ok=True)
    icon = work / "pulse.ico"
    image = Image.new("RGBA", (320, 320))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((8, 8, 312, 312), radius=88, fill="#83bfff")
    points = [(40, 168), (96, 168), (128, 72), (184, 248), (216, 144), (232, 168), (280, 168)]
    pen.line(points, fill="#071728", width=25, joint="curve")
    for x, y in points:
        pen.ellipse((x - 12, y - 12, x + 12, y + 12), fill="#071728")
    image.save(icon, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--onefile",
            "--windowed",
            "--noupx",
            "--noconfirm",
            "--name",
            "Pulse-Windows-x64",
            "--icon",
            str(icon),
            "--paths",
            str(ROOT),
            "--specpath",
            str(work),
            "--workpath",
            str(work / "work"),
            "--distpath",
            str(ROOT / "dist"),
            "--add-data",
            f"{web}:web/dist",
            "--add-data",
            f"{icon}:web/dist",
            "--add-data",
            f"{ROOT / 'pulse/migrations'}:pulse/migrations",
            "--add-data",
            f"{Path(sys.base_prefix) / 'LICENSE.txt'}:licenses",
            str(ROOT / "tools/windows_app.py"),
        ],
        cwd=ROOT,
        check=True,
    )


if __name__ == "__main__":
    build()
