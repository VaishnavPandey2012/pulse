"""Owner-only control plane. Never run a page check in the request process."""

import re
import secrets
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.timezone import now
from django.views.decorators.http import require_GET, require_POST

from pulse.probe import REVISION

from . import channels, evidence, inspection, metrics, network
from .accounts import limited
from .models import Alert, Audit, Finding, Incident, Job, Observation, Runtime, Site, Window

ALL_RULES = {**evidence.RULES, **{k: v[0] for k, v in inspection.RULES.items()}}


def owned(user, pk):
    return get_object_or_404(Site, pk=pk, owner=user)


def latest(site):
    return Observation.objects.filter(site=site).order_by("-at", "-id").first()


@login_required
@require_GET
def home(request):
    items = list(Site.objects.filter(owner=request.user).order_by("-created_at"))
    for site in items:
        site.stats = metrics.summary(site)
        site.latest = latest(site)
    runtime = Runtime.objects.filter(pk=1).first() or Runtime()
    return render(
        request,
        "home.html",
        {
            "sites": items,
            "count": len(items),
            "site_limit": settings.SITE_LIMIT,
            "capacity": settings.CAPACITY,
            "accepting": metrics.admitting() and Site.objects.count() < settings.CAPACITY,
            "heartbeat": runtime.heartbeat,
            "warning": runtime.warning,
            "warning_at": runtime.warning_at,
            "alerts": Alert.objects.filter(site__owner=request.user)
            .select_related("site", "incident")
            .order_by("-created_at")[:30],
        },
    )


def revision(raw):
    value = raw.strip()
    if value and not REVISION.fullmatch(value):
        raise ValueError(
            "Use a public build identifier of up to 64 letters, digits, dots, underscores or hyphens."
        )
    return value


def challenge(site, method):
    network.proof_location(site.host, method)
    site.proof_method = method
    site.proof_token = "pulse-" + secrets.token_urlsafe(32)
    site.proof_expires = now() + timedelta(minutes=30)
    site.generation += 1


@transaction.atomic
def admit(user, raw, method, expected):
    if (
        not metrics.admitting()
        or Site.objects.count() >= settings.CAPACITY
        or Site.objects.filter(owner=user).count() >= settings.SITE_LIMIT
    ):
        raise ValueError("No site slots available. Remove a site or run a separate local instance.")
    url = network.canonical_url(raw)
    site = Site(owner=user, url=url, host=urlsplit(url).hostname, expected=revision(expected))
    challenge(site, method)
    site.save()
    return site


@login_required
@require_POST
def add(request):
    try:
        site = admit(
            request.user,
            request.POST.get("url", ""),
            request.POST.get("method", ""),
            request.POST.get("expected", ""),
        )
    except (ValueError, IntegrityError) as exc:
        messages.error(
            request, "You already added that page." if isinstance(exc, IntegrityError) else str(exc)
        )
        return redirect("/")
    return redirect(f"/sites/{site.pk}/")


@login_required
@require_GET
def detail(request, pk):
    site = owned(request.user, pk)
    manual_at = site.last_manual + timedelta(minutes=10) if site.last_manual else None
    findings = Finding.objects.filter(site=site).exclude(rule__in=site.exclusions)
    return render(
        request,
        "site.html",
        {
            "site": site,
            "stats": metrics.summary(site),
            "latest": latest(site),
            "pending": Job.objects.filter(
                site=site, kind__in=["first", "manual"], done_at=None
            ).exists(),
            "proof_location": network.proof_location(site.host, site.proof_method),
            "observations": Observation.objects.filter(site=site).order_by("-at", "-id")[:96],
            "audits": Audit.objects.filter(site=site).order_by("-at")[:12],
            "findings": sorted(
                findings, key=lambda f: (f.state == "resolved", f.before.get("priority", 9), f.rule)
            ),
            "alerts": Alert.objects.filter(site=site)
            .select_related("incident")
            .order_by("-created_at")[:50],
            "incidents": Incident.objects.filter(site=site).order_by("-opened_at")[:50],
            "rules": ALL_RULES,
            "markdown": f"[![Pulse status]({request.build_absolute_uri('/status/' + site.public_key + '/badge.svg')})]({request.build_absolute_uri('/status/' + site.public_key + '/')})"
            if site.public_key
            else "",
            "public_url": f"/status/{site.public_key}/" if site.public_key else "",
            "retry_at": site.retry_at if site.retry_at and site.retry_at > now() else None,
            "manual_at": manual_at if manual_at and manual_at > now() else None,
            "warning": Runtime.objects.filter(pk=1).values_list("warning", flat=True).first(),
        },
    )


def activate(site, at):
    site.paused = False
    site.next_due = at + timedelta(seconds=1 + (site.pk * 137) % settings.INTERVAL)
    site.next_audit = at + timedelta(seconds=settings.AUDIT_INTERVAL)
    site.streaks = {}
    site.save()
    Window.objects.create(site=site, start=site.next_due, seconds=settings.INTERVAL)


def verify(user, pk):
    with transaction.atomic():
        site = owned(user, pk)
        at = now()
        if (
            site.verified_at
            or not site.proof_token
            or not site.proof_expires
            or site.proof_expires <= at
        ):
            raise ValueError("No active challenge. Request a new code if verification expired.")
        if site.retry_at and site.retry_at > at:
            raise ValueError("Wait one minute between ownership checks.")
        if (
            not metrics.admitting()
            or limited("verify:global", 60, 3600)
            or limited("verify:" + site.host, 6, 3600)
            or limited(f"verify:{user.pk}", 10, 3600)
        ):
            raise ValueError("Verification capacity reached. Retry in one hour.")
        site.retry_at = at + timedelta(minutes=1)
        site.save(update_fields=["retry_at"])
    valid = network.verify(site.host, site.proof_method, site.proof_token)
    with transaction.atomic():
        current = owned(user, pk)
        at = now()
        if (
            not valid
            or current.generation != site.generation
            or current.verified_at
            or current.proof_expires <= at
        ):
            raise ValueError(
                "Proof did not match or expired. Check the exact location and value. DNS updates can take time."
            )
        current.verified_at = at
        current.proof_due = at + timedelta(seconds=settings.PROOF_INTERVAL)
        current.proof_expires = current.retry_at = None
        activate(current, at)
        Job.objects.create(site=current, generation=current.generation, kind="first", slot=at)


def invalidate(site, at):
    site.generation += 1
    Job.objects.filter(site=site, done_at=None).update(done_at=at, error="cancelled")
    Finding.objects.filter(site=site, state="rechecking").update(state="inconclusive", updated_at=at)


def recheck(site, at):
    if site.maintenance_set.filter(start__lte=at, end__gt=at).exists():
        raise ValueError("Checks resume after the current maintenance window.")
    if site.paused or site.proof_due <= at or not metrics.admitting():
        raise ValueError("Wait for active monitoring and valid proof before rechecking.")
    if site.last_manual and site.last_manual + timedelta(minutes=10) > at:
        raise ValueError("Wait ten minutes between manual checks.")
    state, _ = Runtime.objects.get_or_create(pk=1)
    if state.day != at.date():
        state.day, state.manuals = at.date(), 0
    if state.manuals >= settings.MANUAL_CAP:
        raise ValueError("Manual allowance used. Try again after midnight UTC.")
    state.manuals += 1
    state.save(update_fields=["manuals", "day"])
    site.last_manual = at
    Finding.objects.filter(site=site).exclude(state="resolved").exclude(rule__in=site.exclusions).update(
        state="rechecking", updated_at=at
    )
    Job.objects.create(site=site, kind="manual", slot=at, generation=site.generation)


def service_name(value):
    name = " ".join(value.split())
    if not re.fullmatch(r"[\w &()'-]{1,60}", name):
        raise ValueError("Use a short service name without a URL, email or path.")
    return name


def read_lab(request, site):
    report = request.FILES.get("report")
    if not report or report.size > 2_000_000 or limited(f"lab:{site.owner_id}", 10, 86400):
        raise ValueError("Use one Lighthouse JSON file under 2 MB. The limit is ten imports a day.")
    try:
        return evidence.parse_lab(report.read(2_000_001), site.url)
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
        raise ValueError("Invalid Lighthouse report. Check the target, metrics and version.") from None


@transaction.atomic
def change(request, pk, action, lab):
    site = owned(request.user, pk)
    at = now()
    form = request.POST
    if action == "remove":
        channels.forget(site)
        site.delete()
        return "/"
    if action == "challenge" and not site.verified_at:
        challenge(site, form.get("method", ""))
    elif not site.verified_at:
        raise ValueError("Verify hostname ownership first.")
    elif action == "pause" and not site.paused:
        invalidate(site, at)
        site.paused = True
        site.next_due = site.next_audit = None
        site.streaks = {}
        Window.objects.filter(site=site, end=None).update(end=at)
    elif action == "resume" and site.paused:
        activate(site, at)
    elif action == "recheck":
        recheck(site, at)
    elif action == "revision":
        if site.options.get("repo"):
            raise ValueError(
                "Disconnect automatic deployments in Monitoring before changing the revision."
            )
        target = revision(form.get("expected", ""))
        seconds = form.get("grace", "600")
        if not re.fullmatch(r"[0-9]{1,5}", seconds) or int(seconds) > 86400:
            raise ValueError("Choose a grace period between 0 and 86400 seconds.")
        if target == site.expected:
            raise ValueError(
                "Choose a different revision. An unchanged target keeps its grace deadline."
            )
        invalidate(site, at)
        site.expected = target
        site.grace_until = at + timedelta(seconds=int(seconds)) if target else None
        site.streaks.pop("release", None)
        Audit.objects.create(
            site=site,
            at=at,
            kind="release",
            version="1",
            results={"expected": target, "rollback": form.get("rollback") == "on"},
        )
    elif action == "rules":
        rules = sorted(set(form.getlist("exclusions")))
        if not set(rules).issubset(ALL_RULES):
            raise ValueError("Unknown exclusion.")
        invalidate(site, at)
        site.exclusions = rules
    elif action == "import" and lab:
        Audit.objects.create(site=site, at=at, kind="lab", version=lab["version"], results=lab)
    elif action == "publish":
        site.public_name = service_name(form.get("name", ""))
        site.public_key = site.public_key or secrets.token_urlsafe(24)
    elif action == "revoke":
        site.public_key = None
        Incident.objects.filter(site=site).update(shared=False)
    elif action == "share":
        incident = get_object_or_404(
            Incident, site=site, pk=valid_pk(form.get("incident", "")), kind="availability"
        )
        incident.shared = not incident.shared
        incident.save(update_fields=["shared"])
    else:
        raise ValueError("Action unavailable for this site.")
    site.save()
    return f"/sites/{pk}/"


def valid_pk(value):
    if not re.fullmatch(r"[1-9][0-9]{0,17}", value):
        raise Http404
    return int(value)


@login_required
@require_POST
def action(request, pk, action):
    target = f"/sites/{pk}/"
    site = owned(request.user, pk)
    try:
        if action == "verify":
            verify(request.user, pk)
            messages.success(request, "Ownership verified. The first check is queued.")
        else:
            lab = read_lab(request, site) if action == "import" and site.verified_at else None
            target = change(request, pk, action, lab)
            if action == "recheck":
                messages.success(request, "Recheck queued. Refresh to see new evidence.")
            elif action == "revision":
                messages.success(request, "Expected revision updated.")
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect(target)
