"""Private, bounded probes for verified sites. Never run on a web request thread."""

import http.client
import json
import math
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from pulse import github, probe

from . import inspection, network
from .models import Alert, Audit, Incident


def endpoint(site):
    opts = site.options
    url = network.canonical_url(opts["api"])
    if urlsplit(url).hostname != site.host:
        raise ValueError
    response = probe.fetch(url, [site.host], time.monotonic() + 5, redirects=0)
    code = response.status
    expected = opts["code"]
    field = opts.get("field", "")
    if code != expected:
        if code in {401, 403, 407, 429, 451} or 300 <= code < 400:
            return None, f"HTTP {code} · check refused"
        return True, f"HTTP {code} · expected {expected}"
    if not field:
        return False, f"HTTP {code} · matched"
    if response.incomplete or len(response.body) > 262144:
        return None, "JSON too large or incomplete"
    try:
        value = json.loads(response.body)
        for key in field.split("."):
            if not isinstance(value, dict):
                raise KeyError
            value = value[key]
        if not isinstance(value, (str, bool, float, int)) and value is not None:
            raise ValueError
        actual = value if isinstance(value, str) else json.dumps(value)
        if actual == opts["value"]:
            return False, f"HTTP {code} · JSON matched"
    except (ValueError, KeyError, RecursionError, OverflowError):
        pass
    return True, f"HTTP {code} · JSON did not match"


def collect(site, sample, auditing, now):
    """Keep network reads outside the generation-fenced database transaction."""
    opts = site.options
    update = {}
    checks = {}
    if sample.expires:
        days = math.floor((sample.expires - now.timestamp()) / 86400)
        checks["certificate"] = (
            days < 30,
            f"{days} days left · expires {datetime.fromtimestamp(sample.expires, UTC):%d %b %Y}",
        )
    elif sample.error == "TLS failure":
        checks["certificate"] = (True, "TLS validation failed")
    if opts.get("repo"):
        result = github.latest(opts["repo"], opts["environment"])
        update["github"] = result
    if opts.get("api"):
        try:
            checks["api"] = endpoint(site)
        except (ValueError, OSError, http.client.HTTPException):
            checks["api"] = (None, "No verified HTTP response")
    if opts.get("dns"):
        try:
            addresses = sorted(set(probe._resolve(site.host, 443, time.monotonic() + 4)))[:32]
            if not addresses:
                raise ValueError
            update["dns"] = addresses
            changed = addresses != site.signals.get("dns_base", addresses)
            checks["dns"] = (
                changed,
                "Public addresses changed" if changed else "Public addresses match",
            )
        except (ValueError, OSError):
            checks["dns"] = (None, "No safe DNS answer")
    if auditing and sample.html and sample.status == 200:
        try:
            page = inspection.Markup(sample.html)
            rules = page.rules()
            if opts.get("links") or opts.get("lab"):
                extra, assets = inspection.resources(page, site, bool(opts.get("links")))
                if opts.get("links"):
                    rules.update(extra)
                if opts.get("lab"):
                    from .lab import run

                    lab = run(site, sample.html, assets)
                    if lab:
                        rules.update(lab.pop("rules"))
                        update["lab"] = lab
                    else:
                        for name in ("lab", "visual", "axe"):
                            rules[name] = inspection.rule(
                                name, None, "Lab unavailable. Check Chrome or Edge and retry."
                            )
            update["rules"] = rules
        except (ValueError, AssertionError, RecursionError, OverflowError):
            update["rules"] = {}
    update["checks"] = checks
    return update


def event(site, kind, failed, now):
    if failed is None:
        return
    opened = Incident.objects.filter(site=site, kind=kind, closed_at=None).first()
    if bool(opened) == failed:
        return
    if failed:
        opened = Incident.objects.create(site=site, kind=kind, opened_at=now)
    else:
        opened.closed_at = now
        opened.save(update_fields=["closed_at"])
    Alert.objects.create(
        site=site, incident=opened, event="opened" if failed else "resolved", created_at=now
    )


def apply(site, update, results, now):
    signals = site.signals
    if "github" in update:
        result = update["github"]
        signals["deployment"] = {
            "state": result["state"],
            "detail": result["detail"],
            "at": now.isoformat(),
        }
        sha = result["revision"]
        if sha and result["deployed_at"]:
            stamp = datetime.fromisoformat(result["deployed_at"])
            previous = signals.get("success", {})
            if not previous or (stamp, result["id"]) > (
                datetime.fromisoformat(previous["at"]),
                previous["id"],
            ):
                signals["success"] = {"at": stamp.isoformat(), "id": result["id"], "sha": sha}
                target = sha[: site.options["digits"]]
                if site.expected != target:
                    site.expected = target
                    site.grace_until = stamp + timedelta(minutes=10)
                    site.streaks.pop("release", None)
                    Audit.objects.create(
                        site=site,
                        kind="release",
                        version="2",
                        at=now,
                        results={"expected": target, "github": True},
                    )
    if "dns" in update:
        signals["dns_now"] = update["dns"]
        signals.setdefault("dns_base", update["dns"])
    fields = ["signals", "expected", "grace_until"]
    if "lab" in update:
        lab = update["lab"]
        site.capture = lab["png"]
        if not site.baseline:
            site.baseline = site.capture
        signals["lab"] = lab["metrics"]
        fields.extend(["baseline", "capture"])
    if results is not None:
        rules = update.get("rules", {})
        for key, value in rules.items():
            if key not in site.exclusions:
                results[key] = value
                if key in ("links", "assets", "visual", "lab", "axe"):
                    event(site, key, value["failed"], now)
        if site.options.get("lab") and "lab" not in update:
            signals["lab_error"] = True
        else:
            signals.pop("lab_error", None)
    for kind, (failed, summary) in update.get("checks", {}).items():
        signals[kind] = {"failed": failed, "summary": summary, "at": now.isoformat()}
        event(site, kind, failed, now)
    site.save(update_fields=fields)
