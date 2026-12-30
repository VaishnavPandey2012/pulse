"""Incident transitions and safe audit snapshots, called inside the job commit transaction."""

from datetime import datetime

from django.conf import settings

from pulse.decision import decide

from . import evidence
from .models import Alert, Audit, Finding, Incident, Job, Observation, Site
from .network import Sample


def freshness(site: Site, sample: Sample, now: datetime) -> str:
    if sample.verdict != "up" or not site.expected or not sample.revision:
        return "unverified"
    if sample.revision == site.expected:
        return "verified"
    return "pending" if site.grace_until and now < site.grace_until else "stale"


def _transition(site: Site, kind: str, verdict: str, now: datetime) -> None:
    """Apply the existing two-bad/two-good policy independently to reachability and release."""
    bad, good = site.streaks.get(kind, [0, 0])
    incident = Incident.objects.filter(site=site, kind=kind, closed_at=None).first()
    at = now.isoformat()
    _, bad, good, edge = decide(
        dict(
            repo="",
            expected=site.expected,
            deployed_at=at,
            grace_s=0,
            bad=bad,
            good=good,
            failures=2,
            recoveries=2,
        ),
        dict(reachability="down" if verdict == "unreachable" else "up", verdict=verdict),
        at,
        incident is not None,
    )
    site.streaks[kind] = [min(bad, 2), min(good, 2)]
    if edge == "opened":
        incident = Incident.objects.create(site=site, kind=kind, opened_at=now)
    elif edge == "resolved" and incident:
        incident.closed_at = now
        incident.save(update_fields=["closed_at"])
    if edge:
        Alert.objects.create(site=site, incident=incident, event=edge, created_at=now)


def timings(site: Site) -> list[int]:
    """Freeze the initial three comparable results, take two recent values, then add the live sample."""
    previous = list(
        Observation.objects.filter(site=site, verdict="up", ms__isnull=False, error="")
        .order_by("-at", "-id")
        .values_list("ms", flat=True)[:5]
    )[::-1]
    baseline = site.streaks.get("baseline", [])
    if len(previous) >= 5 and len(baseline) == 3:
        return [*baseline, *previous[-2:]]
    return previous


def _audit(site: Site, results: dict, now: datetime) -> None:
    Audit.objects.create(site=site, at=now, kind="light", results=results, version=evidence.VERSION)
    existing = {f.rule: f for f in Finding.objects.filter(site=site)}
    for rule, result in results.items():
        finding = existing.get(rule)
        entry = {**result, "at": now.isoformat(), "version": evidence.VERSION}
        failed = result["failed"]
        if finding is None:
            if failed:
                Finding.objects.create(
                    site=site,
                    rule=rule,
                    state="open",
                    before=entry,
                    after={},
                    first_at=now,
                    updated_at=now,
                )
            continue
        # Keep the last failure and the first successful retest while a fix stays resolved.
        if finding.state == "resolved" and not failed:
            continue
        if finding.before.get("failed") is False and finding.after.get("failed") is True:
            # Following a regression the most recent failure becomes the new baseline.
            finding.before = {**finding.after, "regressed": True}
        if failed is None:
            finding.state = "inconclusive"
        elif not failed:
            finding.state = "resolved"
        elif finding.state == "resolved" or finding.after.get("failed") is False:
            finding.state = "regressed"
            finding.before = finding.after
        else:
            finding.state = "regressed" if finding.before.get("regressed") else "open"
        finding.after = entry
        finding.updated_at = now
        finding.save(update_fields=["state", "before", "after", "updated_at"])


def record(job: Job, site: Site, sample: Sample, results: dict | None, now: datetime) -> None:
    release = freshness(site, sample, now)
    scheduled = job.kind == "check"
    Observation.objects.create(
        site=site,
        job=job,
        at=now,
        status=sample.status,
        ms=sample.ms if sample.status or sample.ms else None,
        verdict=sample.verdict,
        expected=site.expected,
        revision=sample.revision,
        freshness=release,
        error=sample.error,
        scheduled=scheduled,
        runner="local",
    )
    if scheduled:
        previous = site.streaks.get("slot")
        if (
            previous
            and (job.slot - datetime.fromisoformat(previous)).total_seconds() != settings.INTERVAL
        ):
            site.streaks.pop("availability", None)
            site.streaks.pop("release", None)
        if site.streaks.get("expected") != site.expected:
            site.streaks.pop("release", None)
        site.streaks.update(slot=job.slot.isoformat(), expected=site.expected)
        _transition(
            site,
            "availability",
            {"up": "verified", "down": "unreachable"}.get(sample.verdict, "unverified"),
            now,
        )
        _transition(site, "release", "mismatch" if release == "stale" else release, now)
    if sample.verdict == "up" and not sample.error:
        initial = site.streaks.setdefault("baseline", [])
        if len(initial) < 3:
            initial.append(sample.ms)
    site.save(update_fields=["streaks"])
    if results is not None:
        _audit(site, results, now)
    elif job.kind == "manual":
        Finding.objects.filter(site=site, state="rechecking").update(
            state="inconclusive", updated_at=now
        )
