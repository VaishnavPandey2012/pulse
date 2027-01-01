"""Private site options, protected by the existing owner and CSRF checks."""

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.utils.timezone import now
from django.views.decorators.http import require_GET, require_http_methods

from pulse import github

from . import channels, network, signals, sites
from .models import Maintenance


def options(form, site):
    opts = {key: form.get(key) == "on" for key in ("links", "lab", "dns")}
    opts["channels"] = site.options.get("channels", [])
    repo = form.get("repo", "").strip()
    if repo:
        environment = form.get("environment", "").strip()
        github.validate(repo, environment)
        digits = form.get("digits", "40")
        if digits not in ("7", "8", "12", "40"):
            raise ValueError("Pick a supported Git commit length.")
        opts.update(repo=repo, environment=environment, digits=int(digits))
    path = form.get("api", "").strip()
    if path:
        if not path.startswith("/") or path.startswith("//") or not path.isascii():
            raise ValueError("Use a path on this site starting with a single slash.")
        target = network.canonical_url(f"https://{site.host}" + path)
        if urlsplit(target).hostname != site.host:
            raise ValueError("Use a path on this site.")
        code = form.get("code", "200")
        if not re.fullmatch(r"2[0-9]{2}", code):
            raise ValueError("Choose the expected 2xx response.")
        field, value = form.get("field", "").strip(), form.get("value", "").strip()
        if field and not re.fullmatch(r"[\w-]{1,40}(\.[\w-]{1,40}){0,5}", field):
            raise ValueError("Use up to six dot-separated JSON field names.")
        if len(value) > 100 or not value.isprintable():
            raise ValueError("Use a short public value for the JSON comparison.")
        opts.update(api=target, path=path, code=int(code), field=field, value=value if field else "")
    return opts


def reset(site, opts, at):
    old = site.options
    if any(old.get(k) != opts.get(k) for k in ("repo", "environment", "digits")):
        for key in ("deployment", "success"):
            site.signals.pop(key, None)
        site.streaks.pop("release", None)
        site.expected = ""
        site.grace_until = None
    for key in ("dns", "api", "lab", "links"):
        if not opts.get(key) or (
            key == "api" and any(old.get(k) != opts.get(k) for k in ("api", "code", "field", "value"))
        ):
            site.signals.pop(key, None)
            if key == "dns":
                site.signals.pop("dns_now", None)
                site.signals.pop("dns_base", None)
            if key == "lab":
                site.baseline = site.capture = b""
                site.signals.pop("lab_error", None)
            for kind in {"links": ("links", "assets"), "lab": ("lab", "axe", "visual")}.get(key, (key,)):
                # Disabling a rule is not evidence of a recovery.
                site.incident_set.filter(kind=kind, closed_at=None).update(closed_at=at)
    site.options = opts


def schedule(site, form, at):
    try:
        start, end = [
            datetime.strptime(form.get(k, ""), "%Y-%m-%dT%H:%M").replace(tzinfo=UTC)
            for k in ("start", "end")
        ]
    except ValueError:
        raise ValueError("Enter the start and end in UTC.") from None
    if start < at - timedelta(minutes=1) or end <= max(start, at) or end - start > timedelta(days=30):
        raise ValueError("Choose an upcoming window lasting up to 30 days.")
    if Maintenance.objects.filter(site=site, start__lt=end, end__gt=start).exists():
        raise ValueError("This overlaps another window.")
    if Maintenance.objects.filter(site=site, end__gt=at).count() >= 20:
        raise ValueError("This site already has 20 windows.")
    Maintenance.objects.create(site=site, start=start, end=end)


@transaction.atomic
def save(user, pk, form):
    site = sites.owned(user, pk)
    if not site.verified_at:
        raise Http404
    action = form.get("action")
    at = now()
    if action == "options":
        opts = options(form, site)
        if opts != site.options:
            sites.invalidate(site, at)
            reset(site, opts, at)
    elif action == "channels":
        channels.configure(site, form)
    elif action == "baseline" and site.capture:
        site.baseline = site.capture
        site.signals.get("lab", {})["change"] = 0
        signals.event(site, "visual", False, at)
        site.finding_set.filter(rule="visual").delete()
        sites.invalidate(site, at)
    elif action == "dns" and site.signals.get("dns_now"):
        site.signals["dns_base"] = site.signals["dns_now"]
        site.signals["dns"] = {"failed": False, "summary": "Baseline accepted", "at": at.isoformat()}
        signals.event(site, "dns", False, at)
        sites.invalidate(site, at)
    elif action == "schedule":
        schedule(site, form, at)
    elif action == "cancel":
        row = Maintenance.objects.filter(
            site=site, pk=sites.valid_pk(form.get("window", "")), end__gt=at
        ).first()
        if not row:
            raise Http404
        if row.start > at:
            row.delete()
        else:
            row.end = at
            row.save()
    else:
        raise ValueError("No current evidence to accept.")
    site.save()


@login_required
@require_http_methods(["GET", "POST"])
def dashboard(request, pk):
    site = sites.owned(request.user, pk)
    if not site.verified_at:
        raise Http404
    if request.method == "POST":
        try:
            save(request.user, pk, request.POST)
            messages.success(request, "Saved. New checks use these settings.")
        except ValueError as err:
            messages.error(request, str(err))
        except OSError:
            messages.error(request, "Could not save delivery settings. Check local storage.")
        return redirect(f"/sites/{pk}/monitoring/")
    readings = [
        (title, site.signals.get(k))
        for k, title in (
            ("certificate", "TLS certificate"),
            ("dns", "DNS addresses"),
            ("api", "API endpoint"),
        )
    ]
    return render(
        request,
        "monitoring.html",
        {
            "site": site,
            "opt": site.options,
            "signals": site.signals,
            "readings": readings,
            "windows": Maintenance.objects.filter(site=site, end__gt=now()).order_by("start"),
            "latest_audit": site.audit_set.filter(kind="light").order_by("-at").first(),
            "digits": [7, 8, 12, 40],
        },
    )


@login_required
@require_GET
def image(request, pk, kind):
    site = sites.owned(request.user, pk)
    if not site.verified_at or kind not in ("capture", "baseline") or not getattr(site, kind):
        raise Http404
    return HttpResponse(bytes(getattr(site, kind)), content_type="image/png")
