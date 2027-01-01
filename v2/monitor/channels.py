"""Explicit, per-site delivery. Keep destinations separate from monitoring data and exports."""

import http.client
import json
import os
import re
import time
from contextlib import suppress

from django.conf import settings
from django.db import transaction

from pulse import probe

DESKTOP = None


def path_for(site):
    return settings.HOME / f"channels-{site.owner_id}-{site.pk}.json"


def read(site):
    try:
        data = json.loads(path_for(site).read_bytes())
        return data if isinstance(data, dict) else {}
    except (ValueError, OSError):
        return {}


def forget(site):
    path = path_for(site)
    transaction.on_commit(lambda: path.unlink(missing_ok=True))


def configure(site, form):
    channels = read(site)
    for field in ("discord", "telegram", "chat"):
        if form.get(field, "").strip():
            channels[field] = form[field].strip()
    if not form.get("use_discord"):
        channels.pop("discord", None)
    if not form.get("use_telegram"):
        channels.pop("telegram", None)
        channels.pop("chat", None)
    channels["desktop"] = bool(form.get("desktop"))
    endpoints(channels, bool(form.get("use_discord")), bool(form.get("use_telegram")))
    path = path_for(site)
    if not any(channels.values()):
        forget(site)
    else:
        import tempfile

        with tempfile.NamedTemporaryFile(dir=settings.HOME, delete=False) as stream:
            temporary = type(path)(stream.name)
            try:
                stream.write(json.dumps(channels).encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
            except OSError:
                stream.close()
                temporary.unlink(missing_ok=True)
                raise
        try:
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    site.options = {
        **site.options,
        "channels": [k for k in ("desktop", "discord", "telegram") if channels.get(k)],
    }


def endpoints(config, discord, telegram):
    targets = {}
    if discord:
        url = config.get("discord", "")
        if not re.fullmatch(
            r"https://discord\.com/api/webhooks/[0-9]{15,22}/[A-Za-z0-9_-]{30,180}", url
        ):
            raise ValueError("Use the full discord.com webhook URL without query parameters.")
        targets["discord"] = ("discord.com", url[len("https://discord.com") :])
    if telegram:
        token = config.get("telegram", "")
        if not re.fullmatch(r"[0-9]{5,16}:[A-Za-z0-9_-]{20,100}", token) or not re.fullmatch(
            r"-?[1-9][0-9]{0,19}", config.get("chat", "")
        ):
            raise ValueError("Supply a Telegram bot token and numeric chat ID.")
        targets["telegram"] = ("api.telegram.org", f"/bot{token}/sendMessage")
    return targets


def post(host, path, body):
    """One verified TLS request. Discard replies and never follow redirects or retry ambiguously."""
    deadline = time.monotonic() + 5
    probe._pace(host, deadline)
    data = json.dumps(body).encode("utf-8")
    head = (
        f"POST {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: Pulse/2.1\r\n"
        f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\nConnection: close\r\n\r\n"
    )
    with probe._connect(host, True, deadline) as sock:
        sock.settimeout(probe._remaining(deadline))
        sock.sendall(head.encode("ascii") + data)
        response = probe._receive(sock, "https://" + host + "/", deadline)
    return 200 <= response.status < 300


def dispatch(alert):
    site = alert.site
    enabled = site.options.get("channels", [])
    status = {}
    if not enabled or not site.verified_at or site.paused:
        return status
    config = read(site)
    message = f"Pulse · Site {site.pk} · {alert.incident.kind.capitalize()} incident #{alert.incident_id} {alert.event} · {alert.created_at:%Y-%m-%d %H:%M} UTC"
    for channel in enabled:
        status[channel] = "failed"
        with suppress(ValueError, OSError, http.client.HTTPException, KeyError, TypeError):
            if channel == "desktop":
                if DESKTOP is not None:
                    DESKTOP.put_nowait(message)
                    status[channel] = "queued"
                continue
            host, path = endpoints(config, channel == "discord", channel == "telegram")[channel]
            body = (
                {"content": message, "allowed_mentions": {"parse": []}}
                if channel == "discord"
                else {"text": message, "chat_id": config["chat"]}
            )
            if post(host, path, body):
                status[channel] = "accepted"
    return status
