"""Durable single-host scheduling. Keep every network call outside SQLite write transactions."""

from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from . import delivery, evidence, lifecycle, metrics, network, signals
from .models import Alert, Audit, Finding, Incident, Job, Maintenance, Observation, Runtime, Site, Window

LEASE = timedelta(seconds=45)
WARNINGS = {
    "halted": "Checks are stopped by the operator.",
    "deferred": "Check allowance reached. New checks resume after midnight UTC.",
    "closed": "Enrollment is paused to reserve capacity for scheduled checks.",
    "limited": "Daily audits are paused to reserve capacity for scheduled checks.",
    "": "",
}


def _heartbeat(now: datetime) -> Runtime:
    state, _ = Runtime.objects.get_or_create(pk=1)
    if state.check_day != now.date():
        state.check_day, state.checks = now.date(), 0
    state.heartbeat = now
    warning = WARNINGS[metrics.pressure(state, now)]
    if warning != state.warning:
        state.warning_at, state.warning = now, warning
    state.save(update_fields=["heartbeat", "checks", "check_day", "warning", "warning_at"])
    return state


def cleanup(now: datetime, limit: int = 1000) -> int:
    """Remove bounded batches. Keep active incidents, pending deliveries, and current rule state."""
    cutoff = now - timedelta(days=settings.RETENTION_DAYS)
    total = 0
    for rows in (
        Observation.objects.filter(at__lt=cutoff),
        Job.objects.filter(done_at__lt=cutoff),
        Audit.objects.filter(at__lt=cutoff),
        Finding.objects.filter(state="resolved", updated_at__lt=cutoff),
        Alert.objects.filter(created_at__lt=cutoff).filter(
            Q(delivered_at__isnull=False) | Q(attempts__gte=3) | Q(error="uncertain")
        ),
        Incident.objects.filter(closed_at__lt=cutoff).exclude(
            pk__in=Alert.objects.filter(delivered_at=None).values("incident_id")
        ),
        Window.objects.filter(end__lt=cutoff),
        Maintenance.objects.filter(end__lt=cutoff),
    ):
        keys = list(rows.order_by("id").values_list("id", flat=True)[:limit])
        if keys:
            count, _ = rows.filter(pk__in=keys).delete()
            total += count
    return total


def _queue(now: datetime, limit: int, allow_audits: bool) -> None:
    """Generate only the latest slot for each overdue cadence. Leave no backlog of obsolete work."""
    active = Site.objects.filter(verified_at__isnull=False, paused=False)
    for site in active.filter(proof_due__lte=now).order_by("proof_due", "id")[:limit]:
        renewal, _ = Job.objects.get_or_create(
            site=site, kind="proof", slot=site.proof_due, defaults={"generation": site.generation}
        )
        if renewal.generation != site.generation:
            # A settings change can cancel a renewal without changing its deadline.
            # Reset the same job key. The earlier lease cannot commit against the new generation.
            Job.objects.filter(pk=renewal.pk).update(
                generation=site.generation, lease_until=None, attempts=0, done_at=None, error=""
            )
    ready = active.filter(proof_due__gt=now)
    for field, kind, seconds in (
        ("next_due", "check", settings.INTERVAL),
        ("next_audit", "audit", settings.AUDIT_INTERVAL),
    ):
        if kind == "audit" and not allow_audits:
            continue
        interval = timedelta(seconds=seconds)
        due = ready.filter(**{field + "__lte": now}).order_by(field, "id")[:limit]
        for site in due:
            start = getattr(site, field)
            slot = start + (now - start) // interval * interval
            if not Maintenance.objects.filter(site=site, start__lte=slot, end__gt=slot).exists():
                Job.objects.get_or_create(
                    site=site, kind=kind, slot=slot, defaults={"generation": site.generation}
                )
            setattr(site, field, slot + interval)
            site.save(update_fields=[field])


@transaction.atomic
def claim(now: datetime) -> Job | None:
    """BEGIN IMMEDIATE serializes claimers. Attempts fence a delayed process after lease expiry."""
    state = _heartbeat(now)
    pressure = metrics.pressure(state, now)
    if pressure in {"deferred", "halted"}:
        return None
    queue = Job.objects.filter(done_at=None, slot__lte=now)
    # The self-hosted scheduler intentionally runs one network job instance-wide at a time.
    if queue.filter(lease_until__gt=now).exists():
        return None
    queue.filter(
        Q(site__paused=True) | Q(site__verified_at=None) | ~Q(generation=F("site__generation"))
    ).update(done_at=now, error="cancelled")
    queue.filter(kind="check", slot__lte=now - timedelta(seconds=settings.INTERVAL)).update(
        done_at=now, error="missed"
    )
    queue.filter(kind="audit", slot__lte=now - timedelta(seconds=settings.AUDIT_INTERVAL)).update(
        done_at=now, error="missed"
    )
    queue.exclude(kind="proof").filter(
        site_id__in=Maintenance.objects.filter(start__lte=now, end__gt=now).values("site_id")
    ).update(done_at=now, error="maintenance")
    candidates = queue.filter(Q(kind="proof") | Q(site__proof_due__gt=now))
    if pressure or not settings.AUDITS_ENABLED:
        candidates = candidates.exclude(kind="audit")
    job = candidates.select_related("site").order_by("slot", "id").first()
    if job is None:
        return None
    job.attempts += 1
    job.lease_until = now + (
        timedelta(seconds=420)
        if job.site.options.get("lab") and job.kind in {"manual", "first", "audit"}
        else LEASE
    )
    job.save(update_fields=["attempts", "lease_until"])
    state.checks += 1
    state.save(update_fields=["checks"])
    return job


def _ownership(site: Site, now: datetime, verified: bool) -> None:
    if verified:
        site.proof_due = now + timedelta(seconds=settings.PROOF_INTERVAL)
        site.save(update_fields=["proof_due"])
        return
    site.verified_at = site.next_due = site.next_audit = site.proof_due = site.public_key = None
    site.proof_token, site.paused, site.streaks = "", True, {}
    site.generation += 1
    site.save()
    Incident.objects.filter(site=site, shared=True).update(shared=False)
    Window.objects.filter(site=site, end=None).update(end=now)
    Finding.objects.filter(site=site, state="rechecking").update(state="inconclusive", updated_at=now)
    Job.objects.filter(site=site, done_at=None).update(done_at=now, error="ownership lost")


@transaction.atomic
def finish(
    job: Job,
    now: datetime,
    sample: network.Sample | None = None,
    results: dict | None = None,
    verified: bool = False,
    error: str = "",
    extra: dict | None = None,
) -> bool:
    """Commit once only if the owner, target, generation and lease still match."""
    current = (
        Job.objects.filter(
            pk=job.pk,
            attempts=job.attempts,
            done_at=None,
            lease_until__gt=now,
            site__paused=False,
            site__owner_id=job.site.owner_id,
            site__generation=job.generation,
            site__verified_at__isnull=False,
        )
        .select_related("site")
        .first()
    )
    if not current:
        return False
    site = current.site
    if current.kind == "proof":
        _ownership(site, now, verified)
        if not verified:
            error = "ownership lost"
    elif Maintenance.objects.filter(site=site, start__lte=now, end__gt=now).exists():
        error = "maintenance"
    elif sample is not None:
        if extra:
            signals.apply(site, extra, results, now)
        lifecycle.record(current, site, sample, results, now)
    current.done_at, current.error = now, error
    current.save(update_fields=["done_at", "error"])
    return True


def _run(job: Job, at: datetime | None) -> None:
    sample, verified, results, error = None, False, None, ""
    extra = None
    try:
        if job.kind == "proof":
            verified = network.verify(job.site.host, job.site.proof_method, job.site.proof_token)
        else:
            sample = network.fetch(job.site.url)
            if job.kind in {"audit", "first", "manual"} and settings.AUDITS_ENABLED:
                results = evidence.evaluate(sample, lifecycle.timings(job.site), job.site.exclusions)
                if sample.html is None:
                    error = "audit unavailable"
            extra = signals.collect(job.site, sample, results is not None, at or timezone.now())
    except Exception:
        # Do not persist exception messages, response content or transport details.
        error = "runner error"
        if sample is None and job.kind != "proof":
            sample = network.Sample(error=error)
    finish(job, at or timezone.now(), sample, results, verified, error, extra)


def tick(now: datetime | None = None, limit: int = 5) -> int:
    """One bounded iteration. Supply an aware UTC clock only for deterministic tests."""
    count = 0
    at = now or timezone.now()
    batch = max(1, min(limit, 50))
    with transaction.atomic():
        state = _heartbeat(at)
        if state.cleaned_at is None or state.cleaned_at <= at - timedelta(hours=1):
            cleanup(at)
            state.cleaned_at = at
            state.save(update_fields=["cleaned_at"])
        if state.halted:
            return 0
        level = metrics.pressure(state, at)
        if level != "deferred":
            _queue(at, batch, settings.AUDITS_ENABLED and not level)
    for _ in range(batch):
        job = claim(now or timezone.now())
        if not job:
            break
        _run(job, now)
        count += 1
    for _ in range(batch):
        if not delivery.deliver(now or timezone.now()):
            break
    return count
