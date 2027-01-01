"""Build unsigned Windows x64 Pulse 2 from a reviewed source bundle or private preview."""

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import zipfile
from importlib.metadata import distribution
from pathlib import Path

from PIL import Image, ImageDraw

from tools import v2_package
from tools.v2_desktop_build import engine

ROOT = Path(__file__).resolve().parents[1]
NAME = "Pulse-2.1-Windows-x64"


def build(source: Path | None, output: Path | None = None) -> Path:
    if sys.platform != "win32" or platform.machine().upper() not in {"AMD64", "X86_64"}:
        raise SystemExit("Windows x64 is required.")
    work = ROOT / "build/windows-v2"
    target = (output or ROOT / "dist") if source else work / "preview"
    exe = target / f"{NAME}.exe"
    checksum = exe.with_suffix(".exe.sha256")
    if source and (exe.exists() or checksum.exists()):
        raise FileExistsError("Choose a new output directory. Existing builds are preserved.")
    target.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    icon = work / "pulse.ico"
    image = Image.new("RGBA", (320, 320))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((8, 8, 312, 312), radius=96, fill="#94edd3")
    points = [(40, 168), (96, 168), (128, 72), (184, 248), (216, 144), (232, 168), (280, 168)]
    pen.line(points, fill="#062e2b", width=25, joint="curve")
    for x, y in points:
        pen.ellipse((x - 12, y - 12, x + 12, y + 12), fill="#062e2b")
    image.save(icon, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    assets = [
        *engine(work),
        (icon, "."),
        (ROOT / "monitor/static", "monitor/static"),
        (ROOT / "monitor/templates", "monitor/templates"),
        (ROOT / "monitor/migrations/*.py", "monitor/migrations"),
        (Path(sys.base_prefix) / "LICENSE.txt", "licenses"),
        (ROOT / "LICENSE", "licenses"),
        (ROOT / "NOTICE", "licenses"),
    ]
    for name in ("tcl8.6", "tk8.6"):
        file = Path(sys.base_prefix) / "tcl" / name / "license.terms"
        if file.is_file():
            assets.append((file, f"licenses/{name}"))
    for item in distribution("pyinstaller").files or []:
        if item.name == "COPYING.txt":
            assets.append((item.locate(), "licenses/PyInstaller"))
    if source:
        source = source.resolve()
        print(v2_package.verify(source), flush=True)
        with zipfile.ZipFile(source) as archive:
            for path in [
                *ROOT.glob("monitor/**/*.py"),
                *ROOT.glob("monitor/static/*"),
                *ROOT.glob("monitor/templates/**/*.html"),
                ROOT / "pulse/probe.py",
                ROOT / "pulse/decision.py",
                ROOT / "tools/v2_windows.py",
                ROOT / "tools/v2_windows_build.py",
                ROOT / "tools/v2_desktop_build.py",
                *ROOT.glob("tools/lab/package*.json"),
                ROOT / "tools/lab/inspect.mjs",
                ROOT / "tools/lab/NODE-LICENSE.txt",
                ROOT / "requirements-v2.txt",
                ROOT / "LICENSE",
                ROOT / "NOTICE",
            ]:
                name = path.relative_to(ROOT).as_posix()
                if path.is_file() and path.read_bytes().replace(b"\r\n", b"\n") != archive.read(
                    name
                ).replace(b"\r\n", b"\n"):
                    raise ValueError(f"Build file differs from source: {name}")
            if archive.read("THIRD_PARTY.txt") != v2_package.notices(
                {p: archive.read(p) for p in archive.namelist()}
            ):
                raise ValueError("Installed dependencies differ from source")
            (work / "THIRD_PARTY.txt").write_bytes(archive.read("THIRD_PARTY.txt"))
        assets.extend(
            [
                (source, "source"),
                (source.with_suffix(".zip.sha256"), "source"),
                (work / "THIRD_PARTY.txt", "licenses"),
            ]
        )
    if any(ROOT.glob("*.db")) or any(ROOT.glob("db.*")):
        raise ValueError("Remove local databases from the build root.")
    env = os.environ.copy()
    env.update(DJANGO_SETTINGS_MODULE="monitor.settings", PULSE_V2_HOME=str(work / "settings"))
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--windowed",
        "--noupx",
        "--exclude-module",
        "PIL",
        "--noconfirm",
        "--name",
        NAME,
        "--icon",
        str(icon),
        "--paths",
        str(ROOT),
        "--specpath",
        str(work),
        "--workpath",
        str(work / "work"),
        "--distpath",
        str(work / "output"),
        "--hidden-import",
        "monitor.settings",
        "--hidden-import",
        "monitor.urls",
        "--hidden-import",
        "monitor.middleware",
        "--hidden-import",
        "whitenoise.middleware",
        "--collect-submodules",
        "monitor.migrations",
        "--collect-submodules",
        "dns",
        "--collect-data",
        "tzdata",
    ]
    for path, dest in assets:
        cmd.extend(["--add-data", f"{path}:{dest}"])
    subprocess.run([*cmd, str(ROOT / "tools/v2_windows.py")], cwd=ROOT, check=True, env=env)
    staged = work / "output" / exe.name
    with staged.open("rb") as src, exe.open("xb" if source else "wb") as out:
        shutil.copyfileobj(src, out)
    with exe.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    with checksum.open("xb" if source else "wb") as out:
        out.write(f"{digest}  {exe.name}\n".encode("ascii"))
    print(f"{exe.name} {exe.stat().st_size} bytes SHA-256 {digest}")
    return exe


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--source", type=Path)
    group.add_argument("--preview", action="store_true")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    build(args.source, args.output_dir)
