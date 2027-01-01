"""Durable in-app notices and opt-in operator delivery. No user-defined URLs or recipients."""

import ipaddress
import os
import smtplib
import socket
import ssl
import time
from contextlib import suppress
from datetime import datetime, timedelta
from email.message import EmailMessage

from django.db import transaction
from django.db.models import Exists, OuterRef, Q

from pulse import probe

from . import channels
from .models import Alert


class _PinnedSMTP(smtplib.SMTP_SSL):
    """Limit SMTP to one TLS session on an approved public address and a bounded reply stream."""

    def __init__(self, host: str):
        self.deadline = time.monotonic() + 8
        probe.validate_url(f"https://{host}/", [host])
        probe._pace(host, self.deadline)
        super().__init__(
            host=host,
            port=465,
            timeout=8,
            context=ssl.create_default_context(),
            local_hostname="pulse.localhost",
        )

    def _get_socket(self, host: str, port: int, timeout: float) -> ssl.SSLSocket:
        address = probe._resolve(host, port, self.deadline)[0]
        raw = socket.socket(socket.AF_INET6 if ":" in address else socket.AF_INET)
        try:
            raw.settimeout(probe._remaining(self.deadline))
            raw.connect((address, port))
            peer = raw.getpeername()
            if peer[1] != port or ipaddress.ip_address(peer[0]) != ipaddress.ip_address(address):
                raise probe.Blocked("Unexpected mail relay peer.")
            raw.settimeout(probe._remaining(self.deadline))
            return self.context.wrap_socket(raw, server_hostname=host)
        except Exception:
            raw.close()
            raise

    def getreply(self) -> tuple[int, bytes]:
        if self.file is None and self.sock is not None:
            self.file = probe._Wire(self.sock, self.deadline).makefile("rb")
        return super().getreply()


def _send(alert: Alert) -> str:
    if os.getenv("PULSE_V2_SMTP") != "yes":
        return "in-app"
    config = {
        key: os.environ["PULSE_V2_SMTP_" + key] for key in ("HOST", "FROM", "TO", "USER", "PASSWORD")
    }
    if not all(config.values()):
        raise ValueError("Incomplete operator settings")
    message = EmailMessage()
    message["From"], message["To"] = config["FROM"], config["TO"]
    message["Subject"] = f"Pulse incident {alert.event}"
    message["Message-ID"] = f"<pulse-v2-{alert.incident_id}-{alert.event}@localhost>"
    message.set_content(
        f"Incident #{alert.incident_id} {alert.event} at {alert.created_at.isoformat()}. "
        "Review the local operator dashboard."
    )
    client = _PinnedSMTP(config["HOST"].lower())
    try:
        client.login(config["USER"], config["PASSWORD"])
        try:
            client.send_message(message)
        except (smtplib.SMTPServerDisconnected, TimeoutError, ConnectionError, probe.Blocked):
            return "uncertain"
        return "accepted"
    finally:
        with suppress(OSError, smtplib.SMTPException):
            client.close()


def deliver(now: datetime) -> bool:
    """Handle at most one ordered attempt. A lost DATA acknowledgement must not trigger duplicates."""
    with transaction.atomic():
        # A crash after sending could lose the acknowledgement. Never retry blindly.
        Alert.objects.filter(error="sending", next_at__lte=now).update(error="uncertain", next_at=None)
        pending = Alert.objects.filter(delivered_at=None, attempts__lt=3).exclude(error="uncertain")
        earlier = Alert.objects.filter(
            Q(attempts__lt=3) | Q(error="sending"),
            site_id=OuterRef("site_id"),
            id__lt=OuterRef("id"),
            delivered_at=None,
        ).exclude(error="uncertain")
        alert = (
            pending.exclude(error="sending")
            .filter(Q(next_at=None) | Q(next_at__lte=now))
            .filter(~Exists(earlier))
            .order_by("id")
            .first()
        )
        if not alert:
            return False
        alert.attempts += 1
        alert.error = "sending"
        alert.next_at = now + timedelta(seconds=60)
        alert.save(update_fields=["attempts", "error", "next_at"])
    try:
        outcome = _send(alert)
    except (OSError, smtplib.SMTPException, ValueError, KeyError, UnicodeError):
        outcome = "failed" if alert.attempts >= 3 else "retry"
    succeeded = outcome in {"in-app", "accepted"}
    external = {}
    if alert.attempts == 1 and alert.site.options.get("channels"):
        try:
            external = channels.dispatch(alert)
        except Exception:
            external = {"delivery": "unconfirmed"}
    Alert.objects.filter(pk=alert.pk, error="sending", attempts=alert.attempts).update(
        error="" if succeeded else outcome,
        delivered_at=now if succeeded else None,
        next_at=now + timedelta(seconds=60 * 2 ** (alert.attempts - 1)) if outcome == "retry" else None,
        log=[
            *alert.log,
            {"at": now.isoformat(), "outcome": outcome, **({"channels": external} if external else {})},
        ],
    )
    return True
