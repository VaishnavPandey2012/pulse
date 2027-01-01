"""Bounded source inspection and optional same-host resources. No active content runs here."""

import http.client
import json
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from pulse import probe

from .network import canonical_url

LIMIT = 12
BUDGET = 4 * 1024 * 1024
TYPES = {"text/css", "image/webp", "image/jpeg", "image/png", "image/gif", "font/woff2", "image/avif"}
RULES = {
    "structure": (
        "Invalid structured data",
        "Validate the JSON-LD objects, @context and @type, including any @graph entries.",
    ),
    "headings": (
        "Unclear main heading",
        "Use one descriptive h1 so visitors and crawlers can identify this page.",
    ),
    "access": (
        "Accessibility issues",
        "Set the document language, add image alt text and label form fields.",
    ),
    "links": ("Broken links", "Repair or remove missing same-host links, then publish the change."),
    "assets": ("Missing assets", "Check the file path and ensure the asset is part of the deployment."),
    "visual": (
        "Visual change",
        "Compare the captures. Accept the new baseline only if the change was intentional.",
    ),
    "lab": (
        "Lighthouse performance",
        "Inspect large images and render-blocking styles. Retest under the same lab conditions.",
    ),
    "axe": (
        "Browser accessibility issues",
        "Review the listed Lighthouse checks, fix the markup and verify again.",
    ),
}


def rule(name, failed, text):
    title, fix = RULES[name]
    return {
        "title": title,
        "failed": failed,
        "evidence": text,
        "priority": 2,
        "confidence": "medium",
        "impact": "This can change the experience for visitors.",
        "fix": fix,
        "retest": "Publish your changes and use Verify fix.",
    }


def structured(item):
    def node(obj, context=None):
        if not isinstance(obj, dict):
            return False
        context = obj.get("@context") or context
        if not context or not isinstance(context, (str, list, dict)):
            return False
        if "@graph" in obj:
            graph = obj["@graph"]
            return isinstance(graph, list) and bool(graph) and all(node(o, context) for o in graph)
        kind = obj.get("@type")
        return bool(kind) and (
            isinstance(kind, str)
            or (isinstance(kind, list) and all(isinstance(value, str) and value for value in kind))
        )

    try:
        data = json.loads(item)
        return bool(data) and all(node(o) for o in (data if isinstance(data, list) else [data]))
    except (ValueError, RecursionError, OverflowError):
        return False


class Markup(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.links, self.assets, self.fields = [], [], []
        self.labels = set()
        self.language = False
        self.missing = self.headings = self.depth = self.schemas = self.invalid = 0
        self.jsonld = False
        self.base = ""
        self.feed(source)
        self.close()
        if self.jsonld:
            self.invalid += 1

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "base" and not self.base:
            self.base = a.get("href", "")
        if tag == "html":
            self.language = bool(a.get("lang", "").strip())
        if tag == "h1":
            self.headings += 1
        if tag == "img" and "alt" not in a:
            self.missing += 1
        if tag == "label":
            self.depth += 1
            if a.get("for"):
                self.labels.add(a["for"])
        if tag in {"textarea", "select", "input"} and a.get("type", "").lower() not in {
            "hidden",
            "submit",
            "button",
            "reset",
        }:
            if not self.depth and not any(
                a.get(key, "").strip() for key in ("aria-label", "aria-labelledby", "title")
            ):
                self.fields.append(a.get("id", ""))
        if tag == "script" and a.get("type", "").split(";")[0].strip().lower() == "application/ld+json":
            self.jsonld = True
            self.schemas += 1
        if tag == "a" and a.get("href") and len(self.links) < 128:
            self.links.append(a["href"])
        if len(self.assets) < 128:
            if tag in {"script", "img", "video", "source", "audio"} and a.get("src"):
                self.assets.append(a["src"])
            if (
                tag == "link"
                and {"stylesheet", "icon", "preload"} & set(a.get("rel", "").lower().split())
                and a.get("href")
            ):
                self.assets.append(a["href"])

    def handle_endtag(self, tag):
        if tag == "label":
            self.depth = max(0, self.depth - 1)
        if tag == "script" and self.jsonld:
            self.invalid += 1
            self.jsonld = False

    def handle_data(self, data):
        if self.jsonld:
            self.invalid += int(not structured(data))
            self.jsonld = False

    def rules(self):
        unlabelled = sum(key not in self.labels for key in self.fields)
        return {
            "structure": rule(
                "structure",
                bool(self.invalid) if self.schemas else None,
                f"{self.schemas} JSON-LD blocks · {self.invalid} invalid"
                if self.schemas
                else "No JSON-LD declared. Optional for many pages.",
            ),
            "headings": rule("headings", self.headings != 1, f"{self.headings} top-level headings"),
            "access": rule(
                "access",
                bool(not self.language or self.missing or unlabelled),
                f"Language {'set' if self.language else 'missing'} · {self.missing} images without alt · {unlabelled} unlabelled fields",
            ),
        }

    def targets(self, url, include_links):
        host = urlsplit(url).hostname
        try:
            base = urljoin(url, self.base)
        except ValueError:
            return []
        buckets = []
        seen = {url}
        for kind, refs in (("assets", self.assets), ("links", self.links if include_links else [])):
            bucket = []
            for number, ref in enumerate(refs, 1):
                if not ref or ref.startswith("#") or len(ref) > 2048 or "?" in ref:
                    continue
                try:
                    target = canonical_url(urljoin(base, ref.split("#", 1)[0]))
                    if urlsplit(target).hostname != host or target in seen or not target.isascii():
                        continue
                except (ValueError, UnicodeError):
                    continue
                seen.add(target)
                bucket.append((kind, number, target))
            buckets.append(bucket)
        return [b[i] for i in range(max(map(len, buckets))) for b in buckets if i < len(b)]


def resources(page, site, links=True):
    """Non-success due to rate limits, denial or a blocked redirect isn't a broken link."""
    host = site.host
    targets = page.targets(site.url, links)
    deadline = time.monotonic() + 11
    blobs, reports = {}, {}
    remaining = BUDGET
    for kind, number, url in targets[:LIMIT]:
        if time.monotonic() >= deadline or remaining <= 0:
            break
        stats = reports.setdefault(kind, {"good": 0, "bad": [], "unknown": 0})
        try:
            response = probe.fetch(url, [host], min(deadline, time.monotonic() + 4), redirects=0)
        except (ValueError, OSError, http.client.HTTPException):
            stats["unknown"] += 1
            continue
        code = response.status
        remaining -= len(response.body)
        if code in (404, 410):
            stats["bad"].append(f"#{number} HTTP {code}")
        elif 200 <= code < 300:
            stats["good"] += 1
            mime = response.headers.get("content-type", "").split(";")[0].lower().strip()
            if (
                kind == "assets"
                and mime in TYPES
                and remaining >= 0
                and not response.incomplete
                and response.body
                and response.headers.get("content-encoding", "identity") == "identity"
            ):
                blobs[urlsplit(url).path] = (mime, response.body)
        else:
            stats["unknown"] += 1
    results = {}
    for kind in ("links", "assets"):
        stats = reports.get(kind, {"good": 0, "bad": [], "unknown": 0})
        total = sum(t[0] == kind for t in targets)
        bad = stats["bad"]
        checked = stats["good"] + len(bad)
        text = f"{checked} of {total} eligible checked · {len(bad)} missing"
        if bad:
            text += " · " + ", ".join(bad)
        results[kind] = rule(
            kind, True if bad else False if checked and checked == total else None, text
        )
    return results, blobs
