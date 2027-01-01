"""Build a private, repeatable Pulse 2 source bundle from a clean local commit."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import zipfile
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.2.1-alpha.1"
LIMIT = 16 * 1024 * 1024
# These are hashes of the reviewed normalized license texts, not wheel checksums.
LICENSES = {
    "django": ("BSD-3-Clause", "1820f1a27bba0dcf89b5dd2c3e05b224f73ab5bafc1244de521935cfc2531685"),
    "asgiref": ("BSD-3-Clause", "b846415d1b514e9c1dff14a22deb906d794bc546ca6129f950a18cd091e2a669"),
    "dnspython": ("ISC", "c3ea3ff5654b329c19d3bc5f7481af623c3dded4a6145585499f843ad3d741cd"),
    "idna": ("BSD-3-Clause", "1a9a4f0e3d479a27240ddd59a9137a66ab4a0f9dfdc8ca6188cc0bfd85187f04"),
    "sqlparse": ("BSD-3-Clause", "c1938235b80d39e93138eae89edc3af67e18ecbc40d266529fa57b2dce426310"),
    "tzdata": ("Apache-2.0", "efdb21d00fd7c3ba7c9a523984c5d4a037dce65d8f35a4abe2bf58d3a17ff24f"),
    "waitress": ("ZPL-2.1", "3e671db11df687516cc1db5b3d65e4aa383eaca3c20cea3faf53a0f7335d0a3c"),
    "whitenoise": ("MIT", "ebfd469b4fb6b5adada547747e1e8da725ecf20595d54aced043275d4f4a3600"),
}
ASSETS = {
    "inter.woff2": "547e20084dd8c790810ed9d511253308763e1843eaf701fcb2119e6f317074fc",
    "plex.woff2": "4ae77c15808b998b83d3927645b467fd8e6da04a11394f33477a37dac67a99fd",
    "Inter-OFL.txt": "5b9321a4298cfeb6b34354164a1c3afc3db114569984c502b9b35d988fd58c57",
    "Plex-OFL.txt": "37784b44044a4ffd9256702b7c0982c37e5c8887ba90c6dca0479aea93dc898d",
}
REQUIRED = {
    "manage.py",
    "LICENSE",
    "NOTICE",
    "requirements-v2.txt",
    "requirements-dev.txt",
    "monitor/__init__.py",
    "monitor/settings.py",
    "monitor/migrations/0001_initial.py",
    "monitor/migrations/0002_monitoring_options.py",
    "tools/lab/package-lock.json",
    "tools/lab/inspect.mjs",
    "monitor/worker.py",
    "monitor/urls.py",
    "monitor/static/app.css",
    "monitor/static/glass.css",
    "monitor/static/tide.svg",
    "monitor/static/app.js",
    "monitor/templates/base.html",
    "pulse/probe.py",
    "pulse/decision.py",
    "tools/v2_package.py",
    "tools/benchmark.py",
    "tools/axe/package.json",
    "tools/axe/package-lock.json",
    "docs/v2/third-party.md",
    *("monitor/static/" + asset for asset in ASSETS),
}
ALLOWED = re.compile(
    r"manage\.py|LICENSE|NOTICE|(?:CONTRIBUTING|SECURITY)\.md|requirements-(?:v2|dev)\.txt|pyproject\.toml"
    r"|monitor/(?:[a-zA-Z0-9_]+/)*[a-zA-Z0-9_]+\.py"
    r"|monitor/templates/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.html"
    r"|monitor/static/(?:app\.css|glass\.css|app\.js|pulse\.svg|tide\.svg|inter\.woff2|plex\.woff2|(?:Inter|Plex)-OFL\.txt)"
    r"|pulse/(?:[a-z_0-9]+\.py|migrations/[0-9]+\.sql)|tests/(?:__init__|test_[a-z_0-9]+)\.py"
    r"|tools/(?:benchmark|v2_[a-z_0-9]+)\.py|tools/axe/package(?:-lock)?\.json"
    r"|tools/lab/(?:package(?:-lock)?\.json|inspect\.mjs|NODE-LICENSE\.txt)"
    r"|docs/v2/[a-zA-Z0-9_-]+\.md"
    r"|docs/v2/screenshots/(?:before|after|detail)-(?:360|390|768|1440)\.png"
    r"|deploy/v2/(?:Dockerfile(?:\.dockerignore)?|Caddyfile|windows\.txt|\.env\.example|[a-zA-Z0-9_-]+\.(?:yaml|yml|example|conf|sh|md))"
)
SENSITIVE = re.compile(
    rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|[A-Za-z]:[\\/]Users[\\/]|"
    rb"(?:gh[pousr]_|github_pat_|glpat-|sk-proj-)[a-zA-Z0-9_-]{20,}|"
    rb"(?im:^\s*(?:SECRET_KEY|PASSWORD|PULSE_V2_SMTP_PASSWORD)\s*=\s*[\"']?[a-zA-Z0-9_-]{20,})"
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def notices(files: dict[str, bytes]) -> bytes:
    # packaging comes from the development requirements, never the running service.
    from packaging.requirements import Requirement

    pins = {}
    for line in files["requirements-v2.txt"].decode().splitlines():
        if not line or line.startswith("#"):
            continue
        if not re.fullmatch(r"[a-zA-Z0-9_-]+==[0-9.]+", line):
            raise ValueError("Expected exact runtime pins")
        name, version = line.lower().split("==")
        if name in pins:
            raise ValueError(f"Duplicate dependency: {name}")
        pins[name] = version
    if pins.keys() != LICENSES.keys():
        raise ValueError("Review added or removed runtime dependencies")
    parts = [b"Pulse 2.1 third-party notices. Node and lab package licenses accompany the engine."]
    for name, version in sorted(pins.items()):
        package = distribution(name)
        if package.version != version:
            raise ValueError(f"Install the pinned version of {name} before packaging")
        for item in package.requires or []:
            requirement = Requirement(item)
            if requirement.marker and not any(
                requirement.marker.evaluate({"sys_platform": platform, "extra": ""})
                for platform in ("win32", "linux", "darwin")
            ):
                continue
            if (
                pins.get(requirement.name.lower(), "0") not in requirement.specifier
                or requirement.name.lower() not in pins
            ):
                raise ValueError(f"Unpinned dependency of {name}: {requirement.name}")
        texts = [
            path.read_binary().replace(b"\r\n", b"\n")
            for path in sorted(package.files or [], key=str)
            if path.name.lower().startswith(("license", "notice", "copying"))
        ]
        license_id, digest = LICENSES[name]
        if sha(b"\n".join(texts)) != digest:
            raise ValueError(f"Review the installed notices for {name}")
        parts.extend([f"{name} {version} · {license_id}".encode(), *texts])
    for asset, digest in ASSETS.items():
        content = files["monitor/static/" + asset]
        if sha(content) != digest:
            raise ValueError(f"Review the font or notice: {asset}")
        if asset.endswith(".txt"):
            parts.extend([asset.encode(), content])
    return b"\n\n".join(parts)


def check_sources(files: dict[str, bytes]) -> None:
    if missing := REQUIRED - files.keys():
        raise ValueError(f"Missing source files: {sorted(missing)}")
    if len({p.casefold() for p in files}) != len(files):
        raise ValueError("Duplicate names on a case-insensitive filesystem")
    for name, data in files.items():
        if not ALLOWED.fullmatch(name) or SENSITIVE.search(data):
            raise ValueError(f"Unexpected source path or sensitive content in {name}")


def source() -> tuple[str, dict[str, bytes]]:
    if git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("Commit the intended changes and use a clean checkout")
    commit = git("rev-parse", "--verify", "HEAD").decode().strip()
    names = []
    for record in git("ls-tree", "-r", "-z", commit).split(b"\0"):
        if not record:
            continue
        mode, name = record.split(b"\t", 1)
        path = name.decode()
        if ALLOWED.fullmatch(path):
            if not mode.startswith((b"100644 blob ", b"100755 blob ")):
                raise ValueError(f"Refusing link or submodule: {path}")
            names.append(path)
    # Select blobs by immutable commit even if another process checks out a different branch.
    with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", commit, "--", *names))) as archive:
        files = {path: archive.read(path) for path in names}
    check_sources(files)
    return commit, files


def bundle(commit: str, files: dict[str, bytes]) -> bytes:
    entries = {**files, "THIRD_PARTY.txt": notices(files)}
    manifest = {"version": VERSION, "commit": commit, "files": {k: sha(v) for k, v in entries.items()}}
    entries["SOURCE.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in sorted(entries.items()):
            entry = zipfile.ZipInfo(name)  # Fixed timestamp, no machine paths or owner metadata.
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data)
    return buffer.getvalue()


def inspect_bundle(data: bytes) -> str:
    if len(data) > LIMIT:
        raise ValueError("Archive exceeds the portable source budget")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if (
            sum(item.file_size for item in entries) > LIMIT
            or any(
                item.external_attr >> 16 != 0o100644 or item.compress_type != zipfile.ZIP_STORED
                for item in entries
            )
            or len({item.filename for item in entries}) != len(entries)
            or archive.testzip() is not None
        ):
            raise ValueError("Unexpected source ZIP structure or failed CRC")
        files = {item.filename: archive.read(item) for item in entries}
    manifest = json.loads(files.pop("SOURCE.json"))
    if (
        manifest.get("version") != VERSION
        or not re.fullmatch("[0-9a-f]{40,64}", manifest["commit"])
        or manifest.get("files") != {k: sha(v) for k, v in files.items()}
        or not files.pop("THIRD_PARTY.txt")
    ):
        raise ValueError("Invalid source manifest or file hashes")
    check_sources(files)
    return manifest["commit"]


def verify(path: Path) -> str:
    if path.stat().st_size > LIMIT:
        raise ValueError("Archive too large")
    data = path.read_bytes()
    digest = sha(data)
    if path.with_suffix(".zip.sha256").read_text("ascii") != f"{digest}  {path.name}\n":
        raise ValueError("Checksum mismatch")
    commit = inspect_bundle(data)
    return f"{path.name}  {len(data)} bytes  SHA-256 {digest}  commit {commit}"


def build(output: Path) -> Path:
    commit, files = source()
    data = bundle(commit, files)
    if inspect_bundle(data) != commit:
        raise ValueError("Source revision mismatch")
    output.mkdir(parents=True, exist_ok=True)
    path = output / f"Pulse-{VERSION}-{commit[:12]}-source.zip"
    checksum = path.with_suffix(".zip.sha256")
    if path.exists() or checksum.exists():
        raise FileExistsError("Choose an empty destination. Release artifacts are never overwritten.")
    with path.open("xb") as file:
        file.write(data)
    with checksum.open("xb") as sidecar:
        sidecar.write(f"{sha(data)}  {path.name}\n".encode("ascii"))
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--output-dir", type=Path)
    group.add_argument("--verify", type=Path)
    args = parser.parse_args()
    print(verify(args.verify or build(args.output_dir or ROOT / "dist")))
