"""Owner-approved HTTP checks. Bodies and exception text stay inside the probe."""

from __future__ import annotations

import html
import http.client
import io
import ipaddress
import re
import socket
import ssl
import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass
from functools import lru_cache
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

DEMO_URL = "https://demo.invalid/portfolio/"
FIXTURES = ("stale", "match", "missing", "malformed", "outage", "timeout")
_TOKEN_PREFIX = r"(?:gh[pousr]_|github_pat_|glpat-|sk-(?:proj-)?[A-Za-z0-9]{16}|xox[baprs]-|(?:AKIA|ASIA)[A-Z0-9]{16}|eyJ[\w-]+\.)"
REVISION = re.compile(rf"(?!{_TOKEN_PREFIX})[A-Za-z0-9][A-Za-z0-9._-]{{0,63}}")
MAX_BYTES = 1_048_576
REDIRECTS = {301, 302, 303, 307, 308}
TRANSIENT = {408, 500, 502, 503, 504}
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_RESOLVERS = threading.BoundedSemaphore(8)
_RATE_LOCK = threading.Lock()
_NEXT: dict[str, float] = {}


class Blocked(ValueError):
    """A destination, size or resource limit prevented a conclusive check."""


@dataclass
class Response:
    url: str
    status: int
    headers: dict[str, str]
    body: bytes = b""
    expires: int | None = None
    incomplete: bool = False


def validate_url(url: str, hosts: list[str]) -> str:
    """Validate the public target before storing it. DNS is rechecked per request."""
    if (
        not isinstance(url, str)
        or len(url) > 2048
        or not re.fullmatch(r"[!-~]+", url)
        or any(c in url for c in "?#\\")
    ):
        raise ValueError("Use a public ASCII URL without spaces, query or fragment.")
    parts = urlsplit(url)
    host = parts.hostname or ""
    labels = host.split(".")
    default = {"http": 80, "https": 443}.get(parts.scheme)
    if (
        not default
        or parts.netloc.lower() not in (host, f"{host}:{default}")
        or len(host) > 253
        or len(labels) < 2
        or not all(_LABEL.fullmatch(label) for label in labels)
        or not labels[-1][0].isalpha()
        or re.fullmatch(r"0x[a-f0-9]+", labels[-1])
        or labels[-1] in {"local", "localhost", "internal", "invalid", "lan", "arpa", "onion"}
        or parts.path.startswith("//")
    ):
        raise ValueError("Use a public HTTP(S) hostname, default port and no credentials.")
    if not hosts or host not in {entry.lower() for entry in hosts}:
        raise ValueError("Approve the exact destination hostname before checking it.")
    return urlunsplit((parts.scheme, host, parts.path or "/", "", ""))


def _remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return left


def _pace(host: str, deadline: float) -> None:
    # Reserve the next request slot before sleeping, including across worker threads.
    with _RATE_LOCK:
        now = time.monotonic()
        start = max(now, _NEXT.get(host, 0.0))
        if start >= deadline:
            raise Blocked("Host pacing limit reached.")
        if len(_NEXT) > 512:
            for key in [k for k, t in _NEXT.items() if t <= now]:
                del _NEXT[key]
        _NEXT[host] = start + 0.5
    if start > now:
        time.sleep(start - now)


def _public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if not ip.is_global or ip.is_multicast or ip.is_reserved or "%" in address:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        # Exclude transition, translation and special-purpose networks, even on
        # Python builds with older ipaddress classification tables.
        return (
            ip in ipaddress.IPv6Network("2000::/3")
            and ip not in ipaddress.IPv6Network("2001::/23")
            and ip not in ipaddress.IPv6Network("2002::/16")
            and ip not in ipaddress.IPv6Network("3fff::/20")
        )
    return ip not in ipaddress.IPv4Network("192.0.0.0/24") and str(ip) != "168.63.129.16"


def _resolve(host: str, port: int, deadline: float) -> list[str]:
    # getaddrinfo has no portable timeout. A stuck resolver can only occupy
    # one of eight daemon slots and cannot initiate a later connection.
    if not _RESOLVERS.acquire(blocking=False):
        raise Blocked("Resolver busy.")
    result: Future[list[str]] = Future()

    def resolve() -> None:
        try:
            rows = socket.getaddrinfo(host + ".", port, type=socket.SOCK_STREAM)
            result.set_result(list(dict.fromkeys(str(row[4][0]) for row in rows)))
        except (OSError, ValueError) as exc:
            result.set_exception(exc)
        finally:
            _RESOLVERS.release()

    try:
        threading.Thread(target=resolve, daemon=True).start()
    except RuntimeError as exc:
        _RESOLVERS.release()
        raise Blocked("Resolver unavailable.") from exc
    addresses = result.result(timeout=_remaining(deadline))
    if not addresses or not all(_public(ip) for ip in addresses):
        raise Blocked("Non-public DNS result.")
    return sorted(addresses, key=lambda ip: ":" in ip)


@lru_cache(maxsize=1)
def _tls() -> ssl.SSLContext:
    return ssl.create_default_context()


def _connect(host: str, secure: bool, deadline: float) -> socket.socket:
    port = 443 if secure else 80
    addresses = _resolve(host, port, deadline)[:3]
    for i, ip in enumerate(addresses):
        sock = socket.socket(socket.AF_INET6 if ":" in ip else socket.AF_INET)
        try:
            sock.settimeout(_remaining(deadline) / (len(addresses) - i))
            sock.connect((ip, port))
            peer = sock.getpeername()
            if peer[1] != port or ipaddress.ip_address(peer[0]) != ipaddress.ip_address(ip):
                raise Blocked("Unexpected peer.")
            if secure:
                context = _tls()
                sock.settimeout(_remaining(deadline))
                return context.wrap_socket(sock, server_hostname=host)
            return sock
        except Exception as exc:
            sock.close()
            if not isinstance(exc, OSError) or isinstance(exc, ssl.SSLError) or i == len(addresses) - 1:
                raise
    raise Blocked("No usable addresses.")


class _Wire(io.RawIOBase):
    """Enforce one clock and byte budget across status, headers and body reads."""

    def __init__(self, sock: socket.socket, deadline: float):
        self.sock = sock
        self.deadline = deadline
        self.budget = 65_536

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        if self.budget <= 0:
            raise Blocked("Response too large.")
        self.sock.settimeout(_remaining(self.deadline))
        count = self.sock.recv_into(buffer, min(len(buffer), self.budget))
        self.budget -= count
        return count

    def makefile(self, mode: str) -> io.BufferedReader:
        return io.BufferedReader(self)


def _receive(sock: socket.socket, url: str, deadline: float) -> Response:
    wire = _Wire(sock, deadline)
    with http.client.HTTPResponse(wire) as reply:  # type: ignore[arg-type]
        reply.begin()
        headers = {k.lower(): v for k, v in reply.getheaders()}
        response = Response(url, reply.status, headers)
        if isinstance(sock, ssl.SSLSocket):
            cert = sock.getpeercert()
            if cert and cert.get("notAfter"):
                response.expires = ssl.cert_time_to_seconds(str(cert["notAfter"]))
        if reply.status in REDIRECTS and len(reply.headers.get_all("location", [])) > 1:
            raise Blocked("Ambiguous redirect.")
        if not 200 <= reply.status < 300:
            return response
        wire.budget += MAX_BYTES
        if (
            (reply.length is not None and not 0 <= reply.length <= MAX_BYTES)
            or not re.fullmatch(r"[0-9]{1,18}", headers.get("content-length", "0"))
            or reply.status == 206
            or headers.get("content-encoding", "identity").lower() != "identity"
            or any(
                len(reply.headers.get_all(key, [])) > 1
                for key in ("content-length", "content-encoding", "transfer-encoding", "content-type")
            )
            or ("content-length" in headers and "transfer-encoding" in headers)
            or headers.get("transfer-encoding", "chunked").lower() != "chunked"
        ):
            response.incomplete = True
            return response
        response.body = reply.read(MAX_BYTES + 1)
        if len(response.body) > MAX_BYTES or reply.length:
            response.incomplete = True
            response.body = b""
        return response


def _request(url: str, deadline: float, *, extra: dict[str, str] | None = None) -> Response:
    """One hop. Only validated monitor URLs and the fixed GitHub client call this."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    _pace(host, deadline)
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    headers = {
        "Host": host,
        "User-Agent": "Pulse/0.1 (deployment verification)",
        "Accept-Encoding": "identity",
        "Connection": "close",
        **(extra or {}),
    }
    request = f"GET {target} HTTP/1.1\r\n"
    request += "".join(f"{key}: {value}\r\n" for key, value in headers.items())
    with _connect(host, parts.scheme == "https", deadline) as sock:
        sock.settimeout(_remaining(deadline))
        sock.sendall((request + "\r\n").encode("ascii"))
        return _receive(sock, url, deadline)


def fetch(url: str, hosts: list[str], deadline: float, *, redirects: int = 3) -> Response:
    current = validate_url(url, hosts)
    for _ in range(redirects + 1):
        result = _request(current, deadline)
        if result.status not in REDIRECTS or not redirects:
            return result
        location = result.headers.get("location", "")
        if not re.fullmatch(r"[!-~]+", location) or len(location) > 2048:
            raise Blocked("Invalid redirect.")
        target = validate_url(urljoin(current, location), hosts)
        if current.startswith("https:") and target.startswith("http:"):
            raise Blocked("Refusing HTTPS downgrade.")
        current = target
    raise Blocked("Too many redirects.")


def _fixture(name: str, expected: str, deadline: float) -> Response:
    # One private socket pair per request. No listener, address or DNS bypass
    # exists in the public transport. Even fixture output uses the HTTP parser.
    status = "503 Service Unavailable" if name == "outage" else "200 OK"
    value = {"stale": "a17c093", "malformed": "bad marker!"}.get(name, expected)
    marker = f'<meta name="pulse-revision" content="{html.escape(value)}">'
    body = f"<!doctype html><head>{'' if name == 'missing' else marker}</head><body>Portfolio</body>"
    payload = body.encode()
    client, site = socket.socketpair()
    with client, site:
        if name == "timeout":
            deadline = min(deadline, time.monotonic() + 0.01)
        else:
            site.sendall(
                f"HTTP/1.1 {status}\r\nContent-Type: text/html\r\nContent-Length: {len(payload)}\r\n\r\n".encode()
                + payload
            )
        return _receive(client, DEMO_URL, deadline)


class _Markers(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.values: list[str] = []
        self.skip: list[str] = []
        self.after_head = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"template", "noscript", "title", "textarea", "iframe", "xmp"}:
            self.skip.append(tag)
        if not self.skip and tag == "body":
            self.after_head = True
        if self.skip or tag != "meta":
            return
        pairs = dict(attrs)
        if any(k == "name" and (v or "").lower() == "pulse-revision" for k, v in attrs):
            self.values.append(
                (pairs.get("content") or "") if not self.after_head and len(attrs) == len(pairs) else ""
            )

    def handle_endtag(self, tag: str) -> None:
        if not self.skip and tag == "head":
            self.after_head = True
        if self.skip and self.skip[-1] == tag:
            self.skip.pop()


def _interpret(response: Response, mode: str, expected: str) -> tuple[str, str | None, str, str]:
    if mode == "health":
        return (
            "verified",
            None,
            "HTTP success only. Revision unknown.",
            "Continue monitoring.",
        )
    if response.incomplete:
        return (
            "unverified",
            None,
            "Incomplete or unsupported response.",
            "Check size and encoding.",
        )
    media = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if mode == "marker" and media and media not in ("text/html", "application/xhtml+xml"):
        return "unverified", None, "Response is not HTML.", "Use the actual page URL."
    source = response.body.decode("utf-8-sig", errors="replace")
    if mode == "text":
        if expected in source:
            return (
                "verified",
                None,
                "Text found. Revision unknown.",
                "Use a marker for exact verification.",
            )
        return (
            "mismatch",
            None,
            "Expected text absent. Revision unknown.",
            "Check the deployed source.",
        )
    if mode == "file":
        values = [source.strip()]
        evidence = "Version file only. The page may differ."
    else:
        parser = _Markers()
        try:
            parser.feed(source)
            parser.close()
        except (ValueError, AssertionError):
            return "unverified", None, "Invalid HTML.", "Check the HTML source."
        values = parser.values
        evidence = "Revision marker in the served HTML."
    if not values:
        return (
            "unverified",
            None,
            "No pulse-revision marker.",
            "Stamp the final HTML before deploying.",
        )
    if len(values) != 1 or not REVISION.fullmatch(values[0]):
        return (
            "unverified",
            None,
            "Malformed or duplicate revision.",
            "Publish one valid identifier.",
        )
    observed = values[0]
    if not expected:
        return "unverified", observed, evidence, "Confirm the expected deployment."
    if observed == expected:
        return "verified", observed, evidence, "Continue monitoring."
    return (
        "mismatch",
        observed,
        evidence,
        "Check the published artifact, target URL and CDN cache.",
    )


def check(
    url: str,
    expected: str,
    *,
    mode: str = "marker",
    hosts: list[str] | None = None,
    timeout: float = 8,
    retries: int = 1,
    fixture: str | None = None,
) -> dict[str, Any]:
    """Perform one bounded check. Never persist a body, exception or unsafe URL."""
    if mode not in ("marker", "file", "text", "health") or (mode == "text" and not expected):
        raise ValueError("Choose marker, file, non-empty text or health.")
    if not 0.01 <= timeout <= 30 or retries not in (0, 1, 2):
        raise ValueError("Timeout must be 0.01–30 seconds and retries must be 0–2.")
    if fixture is not None and (url != DEMO_URL or fixture not in FIXTURES or len(expected) > 512):
        raise ValueError("Invalid simulation target or fixture.")
    start = time.monotonic()
    deadline = start + timeout
    final_url = url if fixture else validate_url(url, hosts or [])
    status, observed = None, None
    reachability, verdict = "down", "unreachable"
    evidence, action = "No response.", "Check DNS, TLS and availability."
    for attempt in range(retries + 1):
        try:
            result = (
                _fixture(fixture, expected, deadline) if fixture else fetch(url, hosts or [], deadline)
            )
            status, final_url = result.status, result.url
            if 200 <= status < 300:
                reachability = "up"
                verdict, observed, evidence, action = _interpret(result, mode, expected)
                break
            evidence, action = f"HTTP {status}.", "Check the host and published path."
            if status not in TRANSIENT or "retry-after" in result.headers:
                break
        except ValueError:
            reachability, verdict = "unknown", "unverified"
            evidence, action = (
                "Check blocked.",
                "Review the destination, redirects and safety limits.",
            )
            break
        except TimeoutError:
            status, evidence = None, "Request timed out."
        except socket.gaierror:
            status, evidence = None, "Direct DNS lookup failed."
            action = "Check DNS and direct network access. Pulse does not use system proxies."
        except (OSError, http.client.HTTPException):
            status, evidence = None, "Connection, DNS, TLS or HTTP error."
        if attempt == retries or time.monotonic() >= deadline:
            break
    return {
        "status": status,
        "latency_ms": round((time.monotonic() - start) * 1000),
        "final_url": final_url,
        "observed": observed,
        "reachability": reachability,
        "verdict": verdict,
        "evidence": evidence,
        "action": action,
    }
