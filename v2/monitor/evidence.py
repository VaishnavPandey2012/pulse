"""Deterministic page checks. Only bounded, display-safe evidence leaves this module."""

from __future__ import annotations

import argparse
import json
import math
import re
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from statistics import median
from typing import Any

from pulse import probe

from .network import Sample, canonical_url

VERSION = "1.0"
RULES = {
    "title": "Missing page title",
    "description": "Missing meta description",
    "viewport": "Missing mobile viewport",
    "canonical": "Conflicting canonical links",
    "noindex": "Indexing blocked",
    "size": "Large HTML document",
    "slowdown": "Sustained response slowdown",
    "dimensions": "Images without dimensions",
}
_ADVICE = {
    "title": (
        1,
        "high",
        "A clear title helps visitors identify a tab or search result.",
        "Add <title>My portfolio</title> inside <head>, using a specific name for this page.",
    ),
    "description": (
        2,
        "high",
        "Search engines may use a description to preview the page.",
        'Add <meta name="description" content="A short summary of this page."> inside <head>.',
    ),
    "viewport": (
        2,
        "high",
        "A phone may scale a desktop layout down to unreadable text.",
        'Add <meta name="viewport" content="width=device-width, initial-scale=1"> inside <head>.',
    ),
    "canonical": (
        2,
        "high",
        "Contradictory links make the preferred page address ambiguous.",
        "Keep one canonical link to the preferred public URL.",
    ),
    "noindex": (
        1,
        "high",
        "A noindex directive asks search engines to leave this page out.",
        "Remove unintended noindex directives from the HTML and HTTP headers, or exclude this rule.",
    ),
    "size": (
        3,
        "high",
        "A large document may take longer to transfer and parse.",
        "Remove unused markup and move large inline assets into separately cached files.",
    ),
    "slowdown": (
        2,
        "medium",
        "Repeated slow GETs may delay loading. The cause is unknown.",
        "Compare server and cache timings under the same conditions, then repeat the checks.",
    ),
    "dimensions": (
        3,
        "medium",
        "The browser may move content while an image loads.",
        "Supply each image's intrinsic width and height. Exclude this rule if CSS reserves the space.",
    ),
}
_RETEST = "Deploy the change, then select Verify fix to check the served HTML again."
_SENSITIVE = re.compile(
    rf"{probe._TOKEN_PREFIX}|[<>@?=/:\\]|[a-zA-Z0-9_-]{{32,}}|\d{{9,}}|"
    r"\b(?:token|password|secret|bearer|api[-_ ]?key)\b|[^\w .,\-–—|&'()!]",
    re.I,
)


class _Document(HTMLParser):
    """Read source metadata only. Never resolve a link or execute a script."""

    def __init__(self) -> None:
        super().__init__()
        self.inert: list[str] = []
        self.in_title = False
        self.in_head = True
        self.title = ""
        self.description = False
        self.viewport = False
        self.noindex = False
        self.canonical = ""
        self.conflict = False
        self.images = self.missing = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"template", "noscript", "svg", "textarea", "iframe", "xmp", "math"}:
            self.inert.append(tag)
        if self.inert:
            return
        if tag == "body":
            self.in_head = self.in_title = False
        if tag == "title" and self.in_head:
            self.in_title = True
        fields = {k: (v or "").strip() for k, v in attrs}
        if tag == "img" and (fields.get("src") or fields.get("srcset")):
            self.images += 1
            if any(not re.fullmatch(r"[1-9][0-9]*", fields.get(key, "")) for key in ("width", "height")):
                self.missing += 1
        if not self.in_head:
            return
        if tag == "link" and "canonical" in fields.get("rel", "").lower().split():
            href = fields.get("href", "")
            if href:
                self.conflict |= bool(self.canonical and self.canonical != href)
                self.canonical = href
        if tag == "meta" and (content := fields.get("content", "")):
            name = fields.get("name", "").lower()
            if name == "description":
                self.description = True
            if name == "viewport":
                self.viewport = True
            if name == "robots" and re.search(r"\b(?:noindex|none)\b", content, re.I):
                self.noindex = True

    def handle_endtag(self, tag: str) -> None:
        if self.inert:
            if tag == self.inert[-1]:
                self.inert.pop()
            return
        if tag == "title":
            self.in_title = False
        if tag == "head":
            self.in_head = self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title and not self.inert:
            self.title += data[: 256 - len(self.title)]


def _title(text: str) -> str:
    title = " ".join(text.split())
    if not title:
        return "No nonempty title in the page head"
    if _SENSITIVE.search(title) or len(title) > 120:
        return "Title present (text withheld)"
    return f"Title: {title}"


def _timing(values: list[int]) -> tuple[bool | None, str]:
    if len(values) < 6 or any(type(n) is not int or n < 0 for n in values):
        return None, "Need six comparable successful GETs"
    baseline = int(median(values[:3]))
    limit = max(baseline + 200, baseline * 1.5)
    recent = values[-3:]
    evidence = f"Baseline {baseline} ms · recent {', '.join(map(str, recent))} ms"
    if min(recent) > limit:
        return True, evidence
    if max(recent) <= limit:
        return False, evidence
    return None, f"{evidence} · mixed samples"


def evaluate(sample: Sample, timings: list[int], exclusions: list[str]) -> dict[str, dict[str, Any]]:
    """Use previously observed, comparable timings followed by this sample."""
    results: dict[str, tuple[bool | None, str]] = dict.fromkeys(
        RULES, (None, "No complete HTML sample. Previous evidence still applies.")
    )
    encoding = sample.compression
    if sample.verdict == "up":
        results["size"] = None, f"HTML size unavailable · encoding {encoding}"
    if sample.verdict == "up" and sample.status == 200 and sample.html:
        document = _Document()
        try:
            document.feed(sample.html)
            document.close()
        except (AssertionError, ValueError, OverflowError):
            pass
        else:
            page = document
            blocked = page.noindex or sample.noindex
            results.update(
                title=(not page.title.strip(), _title(page.title)),
                description=(
                    not page.description,
                    "Description present" if page.description else "No description",
                ),
                viewport=(not page.viewport, "Viewport present" if page.viewport else "No viewport"),
                canonical=(
                    page.conflict,
                    "Different canonical targets"
                    if page.conflict
                    else "One canonical target"
                    if page.canonical
                    else "No canonical declared",
                ),
                noindex=(
                    blocked,
                    "Noindex directive detected" if blocked else "No noindex directive detected",
                ),
                dimensions=(page.missing > 0, f"{page.missing} of {page.images} images lack dimensions"),
                slowdown=_timing([*timings, sample.ms]),
            )
            if sample.size is not None:
                results["size"] = (
                    sample.size > 256 * 1024,
                    f"{sample.size:,} HTML bytes · encoding {encoding}",
                )
    report = {}
    for key, (failed, evidence) in results.items():
        if key in exclusions:
            continue
        priority, confidence, impact, fix = _ADVICE[key]
        report[key] = {
            "title": RULES[key],
            "priority": priority,
            "confidence": confidence,
            "impact": impact,
            "fix": fix,
            "retest": "Collect three comparable successful GETs." if key == "slowdown" else _RETEST,
            "evidence": evidence,
            "failed": failed,
        }
    return report


def _object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Expected a Lighthouse JSON object.")
    return value


def _metric(value: Any, maximum: float) -> float | None:
    if value is None:
        return None
    if type(value) not in (int, float) or not 0 <= value <= maximum or not math.isfinite(value):
        raise ValueError("Invalid Lighthouse metric.")
    return round(float(value), 4)


def validate_lab(data: dict[str, Any], url: str) -> dict[str, Any]:
    """Project a user-supplied LHR to fixed fields. Never render or save its HTML."""
    _object(data)
    target = canonical_url(url)
    if data.get("runtimeError") or not data.get("requestedUrl"):
        raise ValueError("Supply a completed Lighthouse navigation report.")
    for key in ("requestedUrl", "finalUrl", "mainDocumentUrl", "finalDisplayedUrl"):
        if key in data and canonical_url(data[key]) != target:
            raise ValueError("The report must match the exact verified page.")
    version = data.get("lighthouseVersion")
    if not isinstance(version, str) or not re.fullmatch(r"\d{1,3}\.\d{1,3}\.\d{1,3}", version, re.ASCII):
        raise ValueError("Missing or invalid Lighthouse version.")
    timestamp = data.get("fetchTime")
    if not isinstance(timestamp, str) or len(timestamp) > 40:
        raise ValueError("Missing report time.")
    try:
        at = datetime.fromisoformat(timestamp)
        if at.tzinfo is None or at > datetime.now(UTC) + timedelta(minutes=5) or at.year < 2016:
            raise ValueError
    except (ValueError, OverflowError):
        raise ValueError("Invalid report time.") from None
    settings = _object(data.get("configSettings"))
    device = settings.get("formFactor")
    if device not in ("mobile", "desktop"):
        raise ValueError("Choose a mobile or desktop Lighthouse report.")
    conditions = settings.get("throttlingMethod", "unknown")
    if conditions not in ("simulate", "devtools", "provided", "unknown"):
        raise ValueError("Invalid throttling method.")
    agent = _object(data.get("environment", {})).get("hostUserAgent", data.get("userAgent", ""))
    if not isinstance(agent, str) or len(agent) > 1024:
        raise ValueError("Invalid browser information.")
    browser = re.search(r"(?:HeadlessChrome|Chrome|Chromium)/[0-9]{1,4}(?:\.[0-9]{1,7}){0,3}", agent)
    audits = _object(data.get("audits"))
    performance = _object(_object(data.get("categories")).get("performance"))
    score = _metric(performance.get("score"), 1)
    report = {
        "source": "User supplied · Lighthouse lab",
        "version": version,
        "browser": browser[0] if browser else "unknown",
        "at": at.astimezone(UTC).isoformat(),
        "device": device,
        "conditions": conditions,
        "performance": round(score * 100, 2) if score is not None else None,
    }
    for key, name in (
        ("lcp_ms", "largest-contentful-paint"),
        ("cls", "cumulative-layout-shift"),
        ("tbt_ms", "total-blocking-time"),
    ):
        audit = _object(audits.get(name, {}))
        report[key] = _metric(audit.get("numericValue"), 1000 if key == "cls" else 86_400_000)
    if all(report[key] is None for key in ("performance", "lcp_ms", "cls", "tbt_ms")):
        raise ValueError("The report contains no supported performance measurements.")
    return report


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON key.")
    return fields


def _invalid_number(_: str) -> None:
    raise ValueError("Invalid JSON number.")


def parse_lab(raw: bytes, url: str, *, limit: int = 2_097_152) -> dict[str, Any]:
    """Enforce the upload limit even if Django used a temporary file."""
    if len(raw) > limit:
        raise ValueError("Report exceeds the size limit. Reduce it locally first.")
    try:
        data = json.loads(
            raw.decode("utf-8-sig"), object_pairs_hook=_unique, parse_constant=_invalid_number
        )
    except (ValueError, OverflowError, RecursionError):
        raise ValueError("Supply valid UTF-8 Lighthouse JSON with unique keys.") from None
    return validate_lab(data, url)


def _minimal_lab(report: dict[str, Any], url: str) -> dict[str, Any]:
    """An uploadable projection for large reports. Omit traces, screenshots and requests."""
    score = report["performance"]
    return {
        "requestedUrl": canonical_url(url),
        "lighthouseVersion": report["version"],
        "fetchTime": report["at"],
        "userAgent": report["browser"],
        "configSettings": {"formFactor": report["device"], "throttlingMethod": report["conditions"]},
        "categories": {"performance": {"score": score / 100 if score is not None else None}},
        "audits": {
            "largest-contentful-paint": {"numericValue": report["lcp_ms"]},
            "cumulative-layout-shift": {"numericValue": report["cls"]},
            "total-blocking-time": {"numericValue": report["tbt_ms"]},
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate and reduce an existing Lighthouse report offline."
    )
    parser.add_argument("url", help="Exact approved HTTPS page")
    parser.add_argument("input", type=Path, help="Lighthouse JSON up to 16 MiB")
    parser.add_argument("--output", type=Path, help="Write a new reduced JSON file for private import")
    args = parser.parse_args()
    limit = 16 * 1024 * 1024
    try:
        with args.input.open("rb") as source:
            report = parse_lab(source.read(limit + 1), args.url, limit=limit)
        if args.output:
            with args.output.open("x", encoding="utf-8") as destination:
                json.dump(_minimal_lab(report, args.url), destination)
    except OSError:
        parser.error("Check the input path and choose an unused output path.")
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
