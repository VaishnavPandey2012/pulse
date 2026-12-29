"""Loopback-only owner dashboard. This server is not for Internet exposure."""

import json
import logging
import mimetypes
import os
import re
import secrets
import signal
import threading
import time
import webbrowser
from collections import deque
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .decision import Record
from .service import Service
from .views import snapshot
from .worker import Worker, settings

WEB = Path(__file__).resolve().parent.parent / "web" / "dist"


def dispatch(service: Service, path: str, body: Record) -> None:
    if path == "/api/demo":
        service.demo(body.get("step", "start"))
    elif path == "/api/settings":
        settings(service.store, body)
    elif path == "/api/monitors":
        mid = service.create(body)
        try:
            service.run(mid)
        except ValueError:
            # Already picked up by the scheduler, or all slots busy. Remains due.
            pass
    else:
        match = re.fullmatch(r"/api/monitors/([0-9]{1,12})/(edit|pause|resume|check|delete|audit)", path)
        if not match:
            raise ValueError("Unknown action.")
        mid, action = int(match[1]), match[2]
        if action == "delete":
            if body.get("confirm") is not True:
                raise ValueError("Confirm deletion first.")
            service.delete(mid)
        elif action == "edit":
            service.edit(mid, body)
        elif action in ("pause", "resume"):
            service.pause(mid, action == "pause")
        else:
            service.run(mid, audit=action == "audit")


class OwnerServer(ThreadingHTTPServer):
    daemon_threads = False
    request_queue_size = 16

    def __init__(self, service: Service, port: int):
        self.service = service
        self.session = secrets.token_urlsafe(32)
        self.recent: deque[float] = deque()
        self.gate = threading.Lock()
        self.slots = threading.BoundedSemaphore(16)
        bind = (
            "0.0.0.0"
            if os.getenv("PULSE_CONTAINER") == "1" and Path("/.dockerenv").is_file()
            else "127.0.0.1"
        )
        super().__init__((bind, port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.url = f"http://{self.host}"
        self.cookie_name = f"pulse_{self.server_port}"

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            request.settimeout(10)
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request: Any, client_address: Any) -> None:
        logging.warning('{"event":"request_interrupted"}')


def video_response(file: Path, value: str) -> tuple[int, bytes, str | None]:
    """Serve a single byte range for the local and standalone walkthrough players."""
    size = file.stat().st_size
    bounds = re.fullmatch(r"bytes=([0-9]{0,18})-([0-9]{0,18})", value)
    if not bounds:
        return 200, file.read_bytes(), None
    first, last = bounds.groups()
    start = int(first) if first else max(0, size - int(last or "0"))
    end = min(size - 1, int(last)) if first and last else size - 1
    if start > end:
        return 416, b"", f"bytes */{size}"
    with file.open("rb") as video:
        video.seek(start)
        data = video.read(end - start + 1)
    return 206, data, f"bytes {start}-{end}/{size}"


class Handler(BaseHTTPRequestHandler):
    server: OwnerServer
    server_version = "Pulse"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def reply(
        self,
        status: int,
        data: Record | bytes,
        kind: str = "application/json",
        bootstrap: bool = False,
        content_range: str | None = None,
    ) -> None:
        content = data if isinstance(data, bytes) else json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        if kind == "video/mp4":
            self.send_header("Accept-Ranges", "bytes")
        if content_range is not None:
            self.send_header("Content-Range", content_range)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        if bootstrap:
            self.send_header(
                "Set-Cookie",
                f"{self.server.cookie_name}={self.server.session}; HttpOnly; SameSite=Strict; Path=/api/",
            )
        self.end_headers()
        self.wfile.write(content)

    def valid_host(self) -> bool:
        return self.headers.get_all("Host") == [self.server.host]

    def owner(self) -> bool:
        try:
            cookies = self.headers.get_all("Cookie", [])
            if len(cookies) != 1 or self.headers.get_all("Sec-Fetch-Site", ["same-origin"]) != [
                "same-origin"
            ]:
                return False
            name = self.server.cookie_name
            if sum(part.partition("=")[0].strip() == name for part in cookies[0].split(";")) != 1:
                return False
            cookie = SimpleCookie(cookies[0]).get(name)
            return cookie is not None and secrets.compare_digest(cookie.value, self.server.session)
        except (CookieError, TypeError, ValueError):
            return False

    def do_GET(self) -> None:
        if not self.valid_host():
            return self.reply(403, {"error": "Use the loopback URL printed by Pulse."})
        path = self.path.partition("?")[0]
        if path == "/api/health":
            from .decision import age, utc

            beat = self.server.service.store.value("heartbeat")
            ok = bool(beat and -5 <= age(utc(), beat) <= 15)
            return self.reply(200 if ok else 503, {"worker": "running" if ok else "stale"})
        if path == "/api/public":
            return self.reply(200, snapshot(self.server.service, public=True))
        if path == "/api/state":
            if not self.owner():
                return self.reply(403, {"error": "Reload the dashboard to renew the session."})
            return self.reply(200, snapshot(self.server.service))
        entry = path in ("/", "/welcome", "/status")
        if (
            not entry
            and path not in ("/THIRD_PARTY.txt", "/robots.txt")
            and not re.fullmatch(
                r"/(?:assets/|screenshots/|media/)?[a-zA-Z0-9_.-]+\.(?:js|css|woff2?|svg|png|jpg|ico|webp|mp4|vtt)",
                path,
            )
        ):
            return self.reply(404, {"error": "Not found."})
        file = WEB / ("index.html" if entry else path[1:])
        if not file.is_file() or not file.resolve().is_relative_to(WEB.resolve()):
            return self.reply(404, {"error": "Asset unavailable. Build web/ first."})
        if file.suffix == ".mp4":
            value = "" if self.headers.get("If-Range") else self.headers.get("Range", "")
            status, content, byte_range = video_response(file, value)
            return self.reply(status, content, "video/mp4", content_range=byte_range)
        mime = {
            ".js": "text/javascript",
            ".css": "text/css",
            ".svg": "image/svg+xml",
            ".webp": "image/webp",
            ".vtt": "text/vtt",
        }.get(file.suffix) or mimetypes.guess_type(str(file))[0]
        self.reply(200, file.read_bytes(), mime or "application/octet-stream", bootstrap=path == "/")

    def do_POST(self) -> None:
        if (
            not self.valid_host()
            or not self.owner()
            or self.headers.get_all("Origin") != [self.server.url]
            or self.headers.get_all("X-Pulse") != ["1"]
            or len(self.headers.get_all("Content-Type", [])) != 1
            or self.headers.get_content_type() != "application/json"
        ):
            return self.reply(403, {"error": "Invalid local session or origin. Reload the dashboard."})
        now = time.monotonic()
        with self.server.gate:
            q = self.server.recent
            while q and q[0] < now - 60:
                q.popleft()
            limited = len(q) >= 60
            if not limited:
                q.append(now)
        if limited:
            return self.reply(429, {"error": "Wait a minute before retrying."})
        try:
            lengths = self.headers.get_all("Content-Length", [])
            if (
                len(lengths) != 1
                or not re.fullmatch("[1-9][0-9]{0,3}", lengths[0])
                or "Transfer-Encoding" in self.headers
            ):
                return self.reply(400, {"error": "Provide one explicit JSON body length."})
            length = int(lengths[0])
            if length > 8192:
                return self.reply(413, {"error": "Provide a JSON object up to 8 KiB."})
            raw = self.rfile.read(length)
            if len(raw) != length:
                return self.reply(400, {"error": "Incomplete request."})
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise TypeError()
            dispatch(self.server.service, self.path, body)
            self.reply(200, snapshot(self.server.service))
        except (json.JSONDecodeError, UnicodeError, TypeError, RecursionError, OverflowError):
            self.reply(400, {"error": "Invalid request."})
        except ValueError as exc:
            self.reply(400, {"error": str(exc)[:180]})
        except Exception:
            logging.error('{"event":"api_error"}')
            self.reply(500, {"error": "Operation failed. Reload to check the saved state."})


def serve(service: Service, port: int, browser: bool) -> None:
    worker = Worker(service)
    with OwnerServer(service, port) as server:
        signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
        worker.start()
        print(f"Pulse • {server.url}/   Landing • {server.url}/welcome   Stop with Ctrl+C", flush=True)
        if browser:
            webbrowser.open(server.url + "/")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            worker.close()
