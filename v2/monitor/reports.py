"""Private weekly reports and explicitly published, allowlisted snapshots."""

import io
import statistics
import zipfile
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.utils.timezone import now
from django.views.decorators.http import require_GET

from . import metrics, sites, views
from .models import Site

COLORS = {"up": "087557", "down": "b52c3e", "maintenance": "86590a", "paused": "615489"}


def badge_svg(status):
    label = {
        "up": "reachable",
        "down": "unreachable",
        "maintenance": "maintenance",
        "paused": "paused",
    }.get(status, "unknown")
    color = COLORS.get(status, "475569")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="178" height="24" role="img" aria-label="Pulse {label}">'
        f'<rect width="178" height="24" rx="5" fill="{color}"/><path fill="#152636" d="M5 0H62V24H5Q0 24 0 19V5Q0 0 5 0"/>'
        '<g fill="white" font-family="Verdana,sans-serif" font-size="12" text-anchor="middle">'
        f'<text x="31" y="16">Pulse</text><text x="120" y="16">{label}</text></g></svg>'
    )


@require_GET
def badge(request, key):
    site = get_object_or_404(Site, public_key=key, verified_at__isnull=False)
    return HttpResponse(badge_svg(metrics.summary(site)["health"]), content_type="image/svg+xml")


def download(data, mime, name):
    response = HttpResponse(data, content_type=mime)
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


@login_required
@require_GET
def snapshot(request, pk):
    site = get_object_or_404(
        Site, owner=request.user, pk=pk, verified_at__isnull=False, public_key__isnull=False
    )
    projection = views.projection(site, site.public_name)
    data = io.BytesIO()
    at = now()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("index.html", render_to_string("print.html", {"public": projection, "at": at}))
        z.writestr(
            "badge.svg",
            badge_svg(projection["health"]).replace(
                '<text x="31" y="16">Pulse</text>', f'<text x="31" y="16">{at:%d %b}</text>'
            ),
        )
        z.writestr(
            "README.md",
            "[![Status snapshot](./badge.svg)](./index.html)\n\nStatic snapshot · "
            + at.isoformat()
            + "\nReplace these files to refresh. Revocation cannot remove copies.\n",
        )
    return download(data.getvalue(), "application/zip", "pulse-public-status.zip")


@login_required
@require_GET
def weekly(request, pk):
    site = sites.owned(request.user, pk)
    at = now()
    since = at - timedelta(days=7)
    samples = site.observation_set.filter(at__gt=since, at__lte=at)
    days = []
    for i in range(7):
        start = since + timedelta(days=i)
        rows = list(
            samples.filter(at__gt=start, at__lte=start + timedelta(days=1)).values_list(
                "verdict", "ms", "freshness"
            )
        )
        ms = [v for verdict, v, _ in rows if verdict == "up" and v is not None]
        days.append(
            (
                start + timedelta(days=1),
                len(rows),
                sum(v == "up" for v, _, _ in rows),
                round(statistics.median(ms)) if ms else None,
                sum(r == "stale" for _, _, r in rows),
            )
        )
    data = render_to_string(
        "print.html",
        {
            "site": site,
            "days": days,
            "since": since,
            "at": at,
            "stats": metrics.summary(site, at),
            "incidents": site.incident_set.exclude(closed_at__lte=since).order_by("-opened_at"),
            "findings": site.finding_set.exclude(state="resolved").order_by("rule"),
        },
    )
    return download(data, "text/html; charset=utf-8", f"pulse-week-{at:%Y-%m-%d}.html")
