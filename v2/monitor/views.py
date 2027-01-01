"""Read models, export, healthy-runner signal and deliberately narrow public view."""

import hashlib
import os
import re
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Min
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.timezone import now
from django.views.decorators.http import require_GET, require_http_methods

from . import metrics, sites
from .models import Alert, Audit, Finding, Incident, Job, Observation, Runtime, Site, Window


def _source_path():
    raw = os.getenv("PULSE_V2_SOURCE", "")
    if not raw:
        return None
    path = Path(raw)
    if (
        not re.fullmatch(r"Pulse-0\.2\.[01]-alpha\.1-[0-9a-f]{12}-source\.zip", path.name)
        or not path.is_file()
    ):
        return None
    return path


def source_context(request):
    return {"source_available": bool(_source_path())}


@require_GET
def source(request):
    path = _source_path()
    if not path:
        raise Http404
    try:
        expected = path.with_suffix(".zip.sha256").read_text().split()[0]
        with path.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != expected:
                raise Http404
        return FileResponse(path.open("rb"), as_attachment=True, filename=path.name)
    except (OSError, IndexError):
        raise Http404 from None


@require_GET
def health(request):
    state = Runtime.objects.filter(pk=1).first()
    ok = bool(
        state
        and state.heartbeat
        and now() - state.heartbeat < metrics.HEARTBEAT_LIMIT
        and metrics.pressure(state, now()) not in {"halted", "deferred"}
    )
    return JsonResponse({"status": "ok" if ok else "unknown"}, status=200 if ok else 503)


def projection(site, name):
    stats = metrics.summary(site)
    recent = sites.latest(site)
    return {
        "name": name,
        "health": stats["health"],
        "coverage": stats["coverage"],
        "last_at": recent.at if recent else None,
        "incidents": list(
            Incident.objects.filter(site=site, shared=True, kind="availability")
            .order_by("-opened_at")
            .values("kind", "opened_at", "closed_at")[:20]
        ),
    }


@require_GET
def public(request, key):
    site = get_object_or_404(Site, public_key=key, verified_at__isnull=False)
    return render(request, "status.html", {"public": projection(site, site.public_name)})


@login_required
@require_GET
def preview(request, pk):
    site = get_object_or_404(Site, owner=request.user, pk=pk, verified_at__isnull=False)
    try:
        name = sites.service_name(request.GET.get("name", site.public_name))
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect(f"/sites/{pk}/")
    return render(
        request, "status.html", {"public": projection(site, name), "preview": True, "site": site}
    )


@login_required
@require_GET
def export(request, pk=None):
    rows = Site.objects.filter(owner=request.user)
    if pk:
        rows = rows.filter(pk=pk)
        if not rows.exists():
            raise Http404
    record = {"username": request.user.username, "exported_at": now(), "sites": []}
    for site in rows:
        item = {
            k: getattr(site, k)
            for k in (
                "url",
                "host",
                "created_at",
                "paused",
                "verified_at",
                "proof_method",
                "expected",
                "grace_until",
                "exclusions",
                "public_name",
                "next_due",
            )
        }
        item["published"] = bool(site.public_key)
        item["maintenance"] = list(site.maintenance_set.order_by("start").values("start", "end"))
        for model in (Observation, Audit, Incident, Alert, Finding, Window, Job):
            item[model.__name__.lower()] = list(model.objects.filter(site=site).order_by("pk").values())
        record["sites"].append(item)
    response = JsonResponse(record)
    response["Content-Disposition"] = 'attachment; filename="pulse-history.json"'
    return response


@login_required
@require_http_methods(["GET", "POST"])
def operator(request):
    if not request.user.is_staff:
        raise Http404
    state, _ = Runtime.objects.get_or_create(pk=1)
    if request.method == "POST":
        mode = request.POST.get("action")
        if mode not in ("halt", "resume"):
            raise Http404
        state.halted = mode == "halt"
        state.warning = "Checks stopped by operator." if state.halted else ""
        state.warning_at = now()
        state.save(update_fields=["halted", "warning", "warning_at"])
        return redirect("/operator/")
    due = Job.objects.filter(done_at=None, slot__lte=now())
    checks = state.checks if state.check_day == now().date() else 0
    manuals = state.manuals if state.day == now().date() else 0
    size = sum(p.stat().st_size for p in settings.HOME.glob("v2.sqlite3*") if p.is_file())
    return render(
        request,
        "operator.html",
        {
            "operator": {
                "heartbeat (UTC)": state.heartbeat,
                "status": metrics.pressure(state, now()) or "Ready",
                "warning": state.warning or "None",
                "warning time (UTC)": state.warning_at,
                "oldest queued slot": due.aggregate(value=Min("slot"))["value"],
                "queued jobs": due.count(),
                "overdue sites": Site.objects.filter(next_due__lte=now(), paused=False).count(),
                "audit failures": Job.objects.filter(kind__in=["audit", "first", "manual"])
                .exclude(error__in=["", "cancelled"])
                .count(),
                "alert failures": Alert.objects.exclude(error="").count(),
                "storage": f"{size / 1048576:.2f} MiB",
                "site slots left": max(0, settings.CAPACITY - Site.objects.count()),
                "checks remaining today": max(0, metrics.check_limit() - checks),
                "manual checks left": max(0, settings.MANUAL_CAP - manuals),
            }
        },
    )
