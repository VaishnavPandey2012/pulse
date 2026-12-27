"""Opt-in, one-page audit. Never run as part of a scheduled probe."""

from __future__ import annotations

import http.client
import re
import ssl
import time
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from . import probe

MAX_LINKS = 3
MAX_SECONDS = 25
_AGENT = "Pulse"


def compare(previous: dict[str, str] | None, current: dict[str, str]) -> str:
    """Only compare fields that were observed in both runs."""
    if not previous:
        return "First audit. Run again to compare."
    keys = (previous.keys() & current.keys()) - {"Changes", "Audit"}
    if not keys:
        return "No comparable observations."
    changed = sorted(key for key in keys if previous[key] != current[key])
    if changed:
        return "Changed since the last audit — " + ", ".join(changed)
    return "No changes in comparable observations."


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.titles: list[str] = []
        self.in_title = False
        self.base = ""
        self.canonicals: list[str] = []
        self.indexing: list[str] = []
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        fields = {key: val or "" for key, val in attrs}
        href = fields.get("href", "")
        if tag == "title":
            self.in_title = True
            self.titles.append("")
        if tag == "base" and not self.base:
            self.base = href
        if tag == "link" and "canonical" in fields.get("rel", "").lower().split():
            self.canonicals.append(href)
        if tag == "meta" and fields.get("name", "").lower() == "robots":
            self.indexing.append(fields.get("content", ""))
        if tag == "a" and href and len(self.links) < 100:
            self.links.append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.titles[-1] += data[: 256 - len(self.titles[-1])]


def _metadata(page: _Page, response: probe.Response) -> dict[str, str]:
    title = " ".join(page.titles[0].split())[:120] if page.titles else ""
    if len(page.titles) > 1:
        title = "Multiple titles"
    elif "?" in title or "://" in title or re.search(probe._TOKEN_PREFIX, title):
        title = "Present (sensitive text hidden)"
    canonical = "Missing"
    if len(page.canonicals) > 1:
        canonical = "Multiple canonical links"
    elif page.canonicals and page.canonicals[0]:
        target = urljoin(urljoin(response.url, page.base), page.canonicals[0])
        canonical = "Matches page URL" if target == response.url else "Differs from page URL"
    rules = " ".join([*page.indexing, response.headers.get("x-robots-tag", "")]).lower()
    names = re.findall(r"\b(?:noindex|nofollow|index|follow|none|all)\b", rules)
    return {
        "Title": title or "Missing",
        "Canonical": canonical,
        "Indexing": ", ".join(sorted(set(names))) or "No recognized directives",
    }


def _certificate(response: probe.Response) -> str:
    if response.expires is None:
        return "HTTP only" if response.url.startswith("http:") else "Unknown"
    days = int((response.expires - time.time()) // 86_400)
    return f"{'Warning · ' if days < 30 else ''}{days} days until certificate expiry"


def run(url: str, hosts: list[str]) -> dict[str, str]:
    """One origin, no redirect following, at most six serial GETs in 25 s."""
    report: dict[str, str] = {}
    try:
        url = probe.validate_url(url, hosts)
        host = urlsplit(url).hostname or ""
        deadline = time.monotonic() + MAX_SECONDS
        robots_url = urljoin(url, "/robots.txt")
        response = probe.fetch(robots_url, [host], deadline, redirects=0)
        report["TLS"] = _certificate(response)
        report["robots.txt"] = f"HTTP {response.status}"
        if (
            response.status not in (200, 404, 410)
            or response.incomplete
            or "retry-after" in response.headers
        ):
            return {**report, "Audit": "Could not confirm crawl policy. Stopped."}
        policy = response.body.decode("utf-8-sig", "replace") if response.status == 200 else ""
        # Older Python robotparser versions cannot interpret wildcard or
        # end-anchored rules. Avoid fetching links under an ambiguous policy.
        if re.search(r"(?im)^\s*(?:allow|disallow):[^#\r\n]*[*$]", policy):
            return {**report, "Audit": "Unsupported robots.txt pattern. Stopped."}
        rules = RobotFileParser()
        rules.parse(policy.splitlines())
        interval = max(1.0, float(rules.crawl_delay(_AGENT) or 0))
        rate = rules.request_rate(_AGENT)
        if rate:
            interval = max(interval, rate.seconds / max(1, rate.requests))

        def allowed(target: str) -> bool:
            return target.startswith(urljoin(url, "/")) and rules.can_fetch(_AGENT, target)

        def get(target: str) -> probe.Response:
            if interval + time.monotonic() >= deadline:
                raise TimeoutError
            time.sleep(interval)
            answer = probe.fetch(target, [host], deadline, redirects=0)
            if answer.status in (429, 503) or "retry-after" in answer.headers:
                raise probe.Blocked("Host requested backoff.")
            return answer

        if not allowed(url):
            return {**report, "Audit": "robots.txt disallows this page."}
        page_response = get(url)
        report["Page"] = f"HTTP {page_response.status}"
        if page_response.status != 200 or page_response.incomplete:
            return {**report, "Audit": "Use the final URL of a complete HTML page."}
        page = _Page()
        page.feed(page_response.body.decode("utf-8-sig", "replace"))
        page.close()
        report.update(_metadata(page, page_response))

        def local(link: str) -> str | None:
            try:
                clean = probe.validate_url(urldefrag(link).url, [host])
                return clean if allowed(clean) else None
            except ValueError:
                return None

        sitemaps = rules.site_maps() or [urljoin(url, "/sitemap.xml")]
        sitemap = next((target for link in sitemaps[:10] if (target := local(link))), None)
        report["Sitemap"] = "No permitted same-origin location"
        seen = {robots_url, url}
        if sitemap and sitemap not in seen:
            seen.add(sitemap)
            xml = get(sitemap)
            report["Sitemap"] = f"HTTP {xml.status}"
            if xml.status == 200:
                found = re.search(rb"<(?:urlset|sitemapindex)(?:\s|>)", xml.body[:4096])
                report["Sitemap"] += " · sitemap detected" if found else " · unconfirmed format"
        sample: list[str] = []
        for index, href in enumerate(page.links, start=1):
            if len(sample) == MAX_LINKS:
                break
            link = local(urljoin(urljoin(url, page.base), href))
            if link and link not in seen:
                seen.add(link)
                answer = get(link)
                sample.append(f"Link {index} · HTTP {answer.status}")
        report["Same-site links"] = ", ".join(sample) or "No eligible links"
    except ssl.SSLCertVerificationError:
        report["TLS"] = "Certificate verification failed"
    except TimeoutError:
        report["Audit"] = "Time budget reached. Remaining checks skipped."
    except (
        ValueError,
        OSError,
        http.client.HTTPException,
        AssertionError,
        OverflowError,
    ):
        report["Audit"] = "Stopped by a destination, response or connection limit."
    return report
