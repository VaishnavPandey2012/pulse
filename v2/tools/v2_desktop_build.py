"""Bundle the locked lab engine and make Linux or Apple silicon desktop packages."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE_VERSION = "v22.24.0"
WIN_DIGEST = "f691be7921d1e32d13307f3ed4ef16958d2ea36b69586c5a51043cbd220ca825"


def engine(work):
    lab = ROOT / "tools/lab"
    node = Path(shutil.which("node") or "node")
    if os.name == "nt":
        node = ROOT / ".pulse-lab-runtime/node_modules/node-win-x64/bin/node.exe"
        with node.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != WIN_DIGEST:
                raise ValueError("Unexpected Node binary")
    if subprocess.check_output([node, "--version"]).decode().strip() != NODE_VERSION:
        raise ValueError("Install the pinned Node runtime")
    lock = json.loads((lab / "package-lock.json").read_text("utf8"))
    for name, info in lock["packages"].items():
        if name and not info.get("optional"):
            installed = json.loads((lab / name / "package.json").read_text("utf8"))
            if installed["version"] != info["version"]:
                raise ValueError("Run npm ci in tools/lab before building.")
    payload = work / "lab.zip"
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(lab / "inspect.mjs", "inspect.mjs")
        z.write(lab / "package.json", "package.json")
        for f in sorted((lab / "node_modules").rglob("*")):
            if not f.is_file() or ".bin" in f.parts or f.suffix == ".map":
                continue
            if f.is_symlink() or not f.resolve().is_relative_to(lab.resolve()):
                raise ValueError("Untrusted module path")
            z.write(f, f.relative_to(lab))
    return [(payload, "."), (node, "."), (lab / "NODE-LICENSE.txt", "licenses")]


def snapshot(work):
    """Recreate the source archive from the published, hash-checked tree."""
    from tools import v2_package

    index = json.loads((ROOT / "SOURCE.json").read_bytes())
    path = work / f"Pulse-{index['version']}-{index['commit'][:12]}-source.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name in sorted([*index["files"], "SOURCE.json"]):
            source = (ROOT / name).resolve()
            if not source.is_relative_to(ROOT):
                raise ValueError("Unexpected source file")
            item = zipfile.ZipInfo(name)
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            archive.writestr(item, source.read_bytes())
    data = path.read_bytes()
    v2_package.inspect_bundle(data)
    path.with_suffix(".zip.sha256").write_text(f"{hashlib.sha256(data).hexdigest()}  {path.name}\n")
    return path


def build():
    if sys.platform not in {"linux", "darwin"}:
        raise ValueError("Use tools.v2_windows_build for Windows.")
    work = ROOT / "build/desktop"
    work.mkdir(exist_ok=True, parents=True)
    source = snapshot(work)
    assets = [
        (ROOT / "monitor/static", "monitor/static"),
        (ROOT / "monitor/templates", "monitor/templates"),
        (ROOT / "monitor/migrations/*.py", "monitor/migrations"),
        (source, "source"),
        (source.with_suffix(".zip.sha256"), "source"),
        (ROOT / "THIRD_PARTY.txt", "licenses"),
        (ROOT / "NOTICE", "licenses"),
        (ROOT / "LICENSE", "licenses"),
        (Path(os.__file__).parent / "LICENSE.txt", "licenses"),
        *engine(work),
    ]
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--windowed",
        "--onedir",
        "--noconfirm",
        "--name",
        "Pulse",
        "--paths",
        str(ROOT),
        "--hidden-import",
        "monitor.urls",
        "--hidden-import",
        "monitor.settings",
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
        if not Path(path).is_file() and Path(path).name == "LICENSE.txt":
            continue
        cmd += ["--add-binary" if Path(path).name == "node" else "--add-data", f"{path}:{dest}"]
    subprocess.run(
        [*cmd, str(ROOT / "tools/v2_windows.py")],
        cwd=ROOT,
        check=True,
        env={
            **os.environ,
            "PULSE_V2_HOME": str(work / "settings"),
            "DJANGO_SETTINGS_MODULE": "monitor.settings",
        },
    )
    binary = (
        ROOT / "dist/Pulse.app/Contents/MacOS/Pulse"
        if sys.platform == "darwin"
        else ROOT / "dist/Pulse/Pulse"
    )
    subprocess.run([binary, "--self-test"], cwd=work, check=True, timeout=230)
    if sys.platform == "darwin":
        name = "Pulse-2.1-macOS-arm64.zip"
        subprocess.run(["ditto", "-c", "-k", "--keepParent", "dist/Pulse.app", name], check=True)
    else:
        name = "Pulse-2.1-Linux-x64.tar.gz"
        subprocess.run(["tar", "-czf", name, "-C", "dist", "Pulse"], check=True)
    Path(name + ".sha256").write_text(f"{hashlib.sha256(Path(name).read_bytes()).hexdigest()}  {name}\n")


if __name__ == "__main__":
    build()
