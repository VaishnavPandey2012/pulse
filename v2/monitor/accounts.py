"""Django sessions, password policy and offline one-use recovery."""

import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib import auth, messages
from django.contrib.auth import password_validation
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils.crypto import salted_hmac
from django.utils.timezone import now
from django.views.decorators.http import require_http_methods, require_POST

from . import metrics
from .models import Recovery, Throttle


@transaction.atomic
def limited(key, maximum, seconds):
    """Fixed-window throttles shared across processes. Store only keyed digests."""
    at = now()
    digest = salted_hmac("throttle", key, algorithm="sha256").hexdigest()
    row = Throttle.objects.filter(pk=digest).first()
    if not row or row.until <= at:
        row = Throttle(pk=digest, until=at + timedelta(seconds=seconds))
    if row.count >= maximum:
        return True
    row.count += 1
    row.save()
    return False


def accepting():
    return settings.REGISTRATION and metrics.admitting() and User.objects.count() < settings.ACCOUNT_CAP


def issue_code(user):
    code = secrets.token_urlsafe(24)
    Recovery.objects.update_or_create(owner=user, defaults={"digest": make_password(code)})
    return code


@require_http_methods(["GET", "POST"])
def identity(request, mode):
    def form(message=None, status=200):
        if message:
            messages.error(request, message)
        return render(request, "auth.html", {"mode": mode, "accepting": accepting()}, status=status)

    if request.method == "GET":
        return form()
    username = request.POST.get("username", "").strip().lower()
    password = request.POST.get("password", "")
    if limited("login:" + request.META.get("REMOTE_ADDR", ""), 24, 600) or limited(
        "account:" + username, 8, 600
    ):
        return form("Too many attempts. Try again in ten minutes.", 429)
    if not re.fullmatch(r"[a-z0-9_.-]{1,150}", username) or not 1 <= len(password) <= 256:
        return form(
            "Use a username with letters, numbers, dots, hyphens or underscores and a password up to 256 characters.",
            400,
        )
    if mode == "login":
        user = auth.authenticate(request, username=username, password=password)
        if not user:
            return form("Check your username and password.", 400)
        auth.login(request, user)
        return redirect("/")
    try:
        if len(password) < 12:
            raise ValidationError("Use at least 12 characters for the password.")
        password_validation.validate_password(password, User(username=username))
    except ValidationError as exc:
        return form(" ".join(exc.messages), 400)
    user = User(username=username)
    if mode == "recover":
        entry = (
            Recovery.objects.select_related("owner")
            .filter(owner__username=username, owner__is_active=True)
            .first()
        )
        code = request.POST.get("code", "")[:128]
        if not check_password(code, entry.digest if entry else None) or entry is None:
            return form("Check your username and recovery code.", 400)
        user = entry.owner
    user.set_password(password)
    code = secrets.token_urlsafe(24)
    digest = make_password(code)
    try:
        with transaction.atomic():
            if mode == "register":
                if not accepting():
                    return form("Registration is closed. Existing accounts can still sign in.", 403)
                user.save(force_insert=True)
                Recovery.objects.create(owner=user, digest=digest)
            else:
                if not Recovery.objects.filter(pk=entry.pk, digest=entry.digest).update(digest=digest):
                    return form("Recovery code already used.", 400)
                user.save(update_fields=["password"])
    except IntegrityError:
        return form("That username is unavailable.", 400)
    auth.login(request, user)
    return render(request, "recovery.html", {"code": code})


@require_POST
def sign_out(request):
    auth.logout(request)
    return redirect("/login/")


@login_required
@require_http_methods(["GET", "POST"])
def preferences(request):
    if request.method == "POST":
        password = request.POST.get("password", "")
        action = request.POST.get("action")
        if limited(f"settings:{request.user.pk}", 8, 600):
            messages.error(request, "Try again in ten minutes.")
        elif len(password) > 256 or not request.user.check_password(password):
            messages.error(request, "Check your current password.")
        elif action == "rotate":
            return render(request, "recovery.html", {"code": issue_code(request.user)})
        elif action in ("delete", "sessions"):
            user = request.user
            if action == "delete":
                from .channels import forget

                for site in user.site_set.all():
                    forget(site)
                user.delete()
            else:
                # A fresh salt changes Django's session auth hash for every browser.
                user.set_password(password)
                user.save(update_fields=["password"])
            auth.logout(request)
            return redirect("/login/")
        else:
            messages.error(request, "Choose a supported action.")
    return render(
        request,
        "settings.html",
        {
            "backup": f"History rolls off after {settings.RETENTION_DAYS} days. Active findings and incidents persist. Private backups expire separately."
        },
    )
