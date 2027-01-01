"""Public HTTPS only. The private probe owns wire limits, peer pinning and TLS."""

from __future__ import annotations

import hmac
import http.client
import re
import ssl
import threading
import time
from dataclasses import dataclass, field, replace
from urllib.parse import unquote, urlsplit

import dns.exception
import dns.resolver
import idna

from pulse import probe

_OUTBOUND = threading.BoundedSemaphore(8)
_PROOF_PATH = "/.well-known/pulse-verification.txt"
_ROBOTS = re.compile(r"\b(?:noindex|none)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Sample:
    status: int | None = None
    ms: int = 0
    error: str = ""
    html: str | None = field(default=None, repr=False)
    revision: str = ""
    size: int | None = None
    compression: str = "unknown"
    verdict: str = "unknown"
    noindex: bool = False
    expires: int | None = None


def canonical_url(raw: str) -> str:
    """Store a single absolute page. Never accept bearer data in a URL."""
    if (
        not isinstance(raw, str)
        or len(raw) > 2048
        or any(c.isspace() or ord(c) < 32 or c in "?#\\\x7f" for c in raw)
    ):
        raise ValueError("Use a public HTTPS URL without spaces, a query or a fragment.")
    try:
        parts = urlsplit(raw)
        hostname = parts.hostname or ""
        if parts.scheme != "https" or parts.netloc.lower() not in {hostname, f"{hostname}:443"}:
            raise ValueError
        host = idna.encode(hostname, uts46=True, std3_rules=True).decode("ascii")
    except (ValueError, idna.IDNAError):
        raise ValueError("Use a public HTTPS hostname on port 443 without credentials.") from None
    path = parts.path or "/"
    try:
        decoded = unquote(path, errors="strict")
    except UnicodeError:
        raise ValueError("Use UTF-8 percent escapes for non-ASCII path characters.") from None
    if (
        re.search(r"%(?![0-9a-fA-F]{2})|%(?:2f|5c|25|3f|23)", path, re.I)
        or any(ord(c) < 32 or ord(c) == 127 for c in decoded)
        or any(segment in {".", ".."} for segment in decoded.split("/"))
    ):
        raise ValueError("Use a direct page path without ambiguous escapes or dot segments.")
    return probe.validate_url(f"https://{host}{path}", [host])


def proof_location(host: str, method: str) -> str:
    """All proof names are derived from the exact ASCII hostname, never a user path."""
    if not isinstance(host, str) or canonical_url(f"https://{host}/") != f"https://{host}/":
        raise ValueError("Use the exact registered hostname.")
    if "/" in host:
        raise ValueError("Paths cannot prove control of a host.")
    if method == "file":
        return f"https://{host}{_PROOF_PATH}"
    if method == "dns" and len(host) <= 246:
        return f"_pulse.{host}"
    raise ValueError("Choose a verification file or a supported DNS TXT name.")


def verify(host: str, method: str, token: str) -> bool:
    """Check only the fixed proof location. The caller enforces expiry and single use."""
    if not token or not token.isascii() or len(token) > 256 or not _OUTBOUND.acquire(False):
        return False
    try:
        location = proof_location(host, method)
        expected = token.encode("ascii")
        deadline = time.monotonic() + 8
        if method == "file":
            response = probe.fetch(location, [host], deadline, redirects=0)
            return (
                response.status == 200
                and not response.incomplete
                and len(response.body) <= 512
                and hmac.compare_digest(response.body.strip(), expected)
            )
        # Query only the system-configured recursive resolver. Never contact an
        # authority, nameserver or address specified by the submitting user.
        probe._pace(host, deadline)
        answer = dns.resolver.resolve(
            location + ".", "TXT", search=False, lifetime=probe._remaining(deadline)
        )
        return any(hmac.compare_digest(b"".join(record.strings), expected) for record in answer)
    except (ValueError, OSError, http.client.HTTPException, dns.exception.DNSException):
        return False
    finally:
        _OUTBOUND.release()


def _read(response: probe.Response, ms: int) -> Sample:
    code = response.status
    if code in {401, 403, 407, 451}:
        return Sample(code, ms, "access denied", verdict="denied")
    if code == 429:
        return Sample(code, ms, "rate limited", verdict="limited")
    if 300 <= code < 400:
        return Sample(code, ms, "redirect refused, use the final HTTPS page")
    if not 200 <= code < 300:
        return Sample(code, ms, "HTTP error", verdict="down" if 400 <= code < 600 else "unknown")

    headers = response.headers
    encoding = headers.get("content-encoding", "identity").strip().lower()
    if encoding not in {"identity", "gzip", "deflate", "br", "zstd"}:
        encoding = "other"
    media = headers.get("content-type", "").split(";", 1)[0].strip().lower()
    size = None if response.incomplete else len(response.body)
    problem = ""
    source = None
    observed = None
    if response.incomplete or encoding != "identity":
        problem = "incomplete or unsupported body"
    elif media not in {"text/html", "application/xhtml+xml"} or not response.body:
        problem = "no HTML document"
    else:
        try:
            source = response.body.decode("utf-8-sig")
            _, observed, _, _ = probe._interpret(response, "marker", "")
        except (UnicodeError, AssertionError, ValueError, OverflowError):
            problem = "invalid HTML document"
            source = None
    return Sample(
        code,
        ms,
        problem,
        source,
        observed or "",
        size,
        encoding,
        "up",
        bool(_ROBOTS.search(headers.get("x-robots-tag", ""))),
    )


def fetch(url: str) -> Sample:
    """One approved page per sample. No redirects, retries, cookies or auth headers."""
    start = time.monotonic()

    def elapsed() -> int:
        return round((time.monotonic() - start) * 1000)

    if not _OUTBOUND.acquire(False):
        return Sample(error="runner busy")
    try:
        target = canonical_url(url)
        host = urlsplit(target).hostname or ""
        response = probe.fetch(target, [host], start + 8, redirects=0)
        return replace(_read(response, elapsed()), expires=response.expires)
    except ssl.SSLError:
        # SSLCertVerificationError is also a ValueError on CPython.
        return Sample(None, elapsed(), "TLS failure", verdict="down")
    except ValueError:
        return Sample(None, elapsed(), "destination or response blocked")
    except TimeoutError:
        return Sample(None, elapsed(), "timeout", verdict="down")
    except (ConnectionError, http.client.HTTPException):
        return Sample(None, elapsed(), "connection or HTTP failure", verdict="down")
    except OSError:
        # E.g. local DNS resolver unavailable. Never assert an outage from it.
        return Sample(None, elapsed(), "network or DNS error")
    finally:
        _OUTBOUND.release()
