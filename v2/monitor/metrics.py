"""Private check statistics and conservative limits for the portable worker."""

from datetime import datetime, timedelta

from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone

from .models import Maintenance, Observation, Runtime, Site, Window

HEARTBEAT_LIMIT = timedelta(seconds=60)


def check_limit() -> int:
    """Leave at least 30% headroom. This is a local job limit, not a provider quota."""
    return max(0, settings.CHECK_CAP * 7 // 10)


def pressure(runtime: Runtime, now: datetime) -> str:
    used = runtime.checks if runtime.check_day == now.date() else 0
    limit = check_limit()
    if runtime.halted:
        return "halted"
    if used >= limit:
        return "deferred"
    if used * 100 >= limit * 98:
        return "closed"
    if used * 100 >= limit * 95:
        return "limited"
    return ""


def admitting(now: datetime | None = None) -> bool:
    state = Runtime.objects.filter(pk=1).first() or Runtime(pk=1)
    return pressure(state, now or timezone.now()) not in {"deferred", "closed", "halted"}


def expected_slots(site: Site, since: datetime, now: datetime) -> int:
    """Count exact scheduled slots in [since, now], restricting each to its [start, end) window."""
    count = 0
    windows_off = list(Maintenance.objects.filter(site=site, end__gt=since, start__lte=now))
    windows = Window.objects.filter(site=site, start__lte=now).filter(Q(end=None) | Q(end__gt=since))
    for window in windows:
        step = timedelta(seconds=window.seconds)
        first = max(0, -((window.start - since) // step))
        last = (now - window.start) // step
        if window.end is not None:
            last = min(last, (window.end - window.start - timedelta(microseconds=1)) // step)
        count += max(0, last - first + 1)
        for pause in windows_off:
            lo = max(first, -((window.start - pause.start) // step))
            hi = min(last, (pause.end - window.start - timedelta(microseconds=1)) // step)
            count -= max(0, hi - lo + 1)
    return count


def summary(site: Site, now: datetime | None = None) -> dict:
    now = now or timezone.now()
    # A rolling week excludes the left endpoint, including at an exact 15-minute boundary.
    since = now - timedelta(days=min(7, settings.RETENTION_DAYS)) + timedelta(microseconds=1)
    samples = Observation.objects.filter(site=site, at__gte=since, at__lte=now)
    totals = samples.filter(verdict__in=("up", "down")).aggregate(
        eligible=Count("id"),
        successful=Count("id", filter=Q(verdict="up")),
        covered=Count("id", filter=Q(scheduled=True, job__slot__gte=since, job__slot__lte=now)),
    )
    expected = expected_slots(site, since, now)
    covered = min(totals["covered"], expected)
    latest = samples.order_by("-at", "-id").first()
    state = Runtime.objects.filter(pk=1).first()
    health = "unknown"
    if site.verified_at is None:
        health = "unverified"
    elif site.paused:
        health = "paused"
    elif Maintenance.objects.filter(site=site, start__lte=now, end__gt=now).exists():
        health = "maintenance"
    elif (
        state
        and state.heartbeat
        and now - state.heartbeat < HEARTBEAT_LIMIT
        and pressure(state, now) not in {"deferred", "halted"}
        and site.next_due
        and site.next_due > now - HEARTBEAT_LIMIT
        and site.proof_due
        and site.proof_due > now
        and latest
        and latest.at >= site.verified_at
        and now - latest.at < timedelta(seconds=settings.INTERVAL) + HEARTBEAT_LIMIT
    ):
        health = latest.verdict
    return {
        **totals,
        "availability": round(100 * totals["successful"] / totals["eligible"], 2)
        if totals["eligible"]
        else None,
        "coverage": round(100 * covered / expected, 2) if expected else None,
        "expected": expected,
        "gaps": expected - covered,
        "health": health,
    }
