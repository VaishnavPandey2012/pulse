"""Bounded scheduler and transactional outbox. No email leaves this machine by default."""

import json
import logging
import os
import smtplib
import ssl
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from email.message import EmailMessage

from .decision import Record, offset, utc
from .service import Service
from .store import Store


def smtp_ready() -> bool:
    return os.getenv("PULSE_ENABLE_SMTP") == "yes" and all(
        os.getenv("PULSE_SMTP_" + key) for key in ("HOST", "FROM", "TO", "USER", "PASSWORD")
    )


def settings(store: Store, body: Record) -> None:
    days, email = (
        body.get("retention_days", int(store.value("retention_days", "30"))),
        body.get("email", store.value("email", "off")),
    )
    if type(days) is not int or not 1 <= days <= 365 or email not in ("off", "capture", "smtp"):
        raise ValueError("Choose 1–365 days and an available delivery channel.")
    if email == "smtp" and not smtp_ready():
        raise ValueError("SMTP is disabled on this server.")
    with store.transaction() as db:
        db.execute("INSERT OR REPLACE INTO metadata VALUES ('retention_days',?)", (str(days),))
        db.execute("INSERT OR REPLACE INTO metadata VALUES ('email',?)", (email,))
        db.execute(
            """UPDATE notifications SET state='cancelled',detail='Delivery channel changed'
                  WHERE channel<>? AND state IN ('queued','retry')""",
            (email,),
        )


def deliver(store: Store, now: str | None = None) -> bool:
    at = now or utc()
    with store.transaction() as db:
        row = db.execute(
            """SELECT * FROM notifications n WHERE next_at<=? AND state IN ('queued','retry')
            AND NOT EXISTS (SELECT 1 FROM notifications earlier
                WHERE earlier.monitor_id=n.monitor_id AND earlier.id<n.id
                AND earlier.state IN ('queued','retry','sending'))
            ORDER BY n.id LIMIT 1""",
            (at,),
        ).fetchone()
        if not row:
            return False
        nid, channel = row["id"], row["channel"]
        db.execute("UPDATE notifications SET state='sending',attempts=attempts+1 WHERE id=?", (nid,))
        name = store.get(row["monitor_id"])["name"]
    state, detail = "sent", "Accepted by SMTP server"
    try:
        msg = EmailMessage()
        msg["Subject"] = f"Pulse incident {row['kind']} · {name}"
        msg["Message-ID"] = f"<pulse-{row['incident_id']}-{row['kind']}@localhost>"
        msg.set_content(
            f"Incident #{row['incident_id']} {row['kind']} at {row['at']}. See the local dashboard for evidence."
        )
        if channel == "capture":
            msg["From"], msg["To"] = "pulse@localhost", "owner@localhost"
            folder = store.path.parent / "mail"
            folder.mkdir(exist_ok=True, mode=0o700)
            store.mail_file(nid).write_bytes(msg.as_bytes())
            state, detail = "captured", "Saved to the local mail folder"
        elif channel == "smtp" and smtp_ready():
            msg["From"], msg["To"] = os.environ["PULSE_SMTP_FROM"], os.environ["PULSE_SMTP_TO"]
            client = smtplib.SMTP_SSL(
                os.environ["PULSE_SMTP_HOST"], 465, timeout=8, context=ssl.create_default_context()
            )
            try:
                client.login(os.environ["PULSE_SMTP_USER"], os.environ["PULSE_SMTP_PASSWORD"])
                try:
                    client.send_message(msg)
                except (smtplib.SMTPServerDisconnected, TimeoutError, ConnectionError):
                    state, detail = "uncertain", "Transport interrupted during delivery. Check receipt."
            finally:
                # A failed QUIT cannot undo a successful DATA acknowledgement.
                with suppress(OSError, smtplib.SMTPException):
                    client.quit()
                with suppress(OSError, smtplib.SMTPException):
                    client.close()
        else:
            raise ValueError("SMTP disabled")
    except (OSError, smtplib.SMTPException, ValueError, KeyError, UnicodeError):
        state = "failed" if row["attempts"] >= 2 else "retry"
        detail = "Delivery failed. Check local configuration."
    with store.transaction() as db:
        if db.execute(
            "UPDATE notifications SET state=?,detail=?,next_at=? WHERE id=?",
            (state, detail, offset(at, 60 * (2 ** row["attempts"])), nid),
        ).rowcount:
            db.execute(
                "INSERT INTO attempts(notification_id,at,outcome) VALUES(?,?,?)", (nid, at, state)
            )
        elif channel == "capture":
            store.mail_file(nid).unlink(missing_ok=True)
    return True


class Worker:
    def __init__(self, service: Service):
        self.service = service
        self.stop = threading.Event()
        self.refill = threading.Event()
        self.thread = threading.Thread(target=self.loop, name="scheduler")
        self.mail = threading.Thread(target=self.notify, name="outbox")
        self.pool = ThreadPoolExecutor(max_workers=4)
        self.pending: set[int] = set()

    def start(self) -> None:
        with self.service.store.transaction() as db:
            db.execute("""UPDATE notifications SET state='uncertain',detail='Interrupted during delivery. Check receipt.'
                       WHERE state='sending'""")
        self.thread.start()
        self.mail.start()

    def close(self) -> None:
        self.stop.set()
        self.refill.set()
        self.thread.join()
        self.mail.join()
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.service.store.set_value("heartbeat", "")

    def notify(self) -> None:
        while not self.stop.is_set():
            try:
                busy = deliver(self.service.store)
            except Exception:
                logging.error(json.dumps({"event": "outbox_error"}))
                busy = False
            self.stop.wait(0.2 if busy else 2)

    def loop(self) -> None:
        cleanup = 0.0
        while not self.stop.is_set():
            self.refill.clear()
            try:
                if time.monotonic() >= cleanup:
                    self.service.store.cleanup()
                    cleanup = time.monotonic() + 3600
                self.tick()
            except Exception:
                logging.error(json.dumps({"event": "scheduler_error"}))
            self.refill.wait(2)

    def tick(self) -> None:
        store, now = self.service.store, utc()
        store.set_value("heartbeat", now)
        with store.transaction() as db:
            for row in db.execute(
                "SELECT id,generation,next_check FROM monitors WHERE next_check<=? ORDER BY next_check,id LIMIT 8",
                (now,),
            ):
                if len(self.pending | self.service.active) >= 4:
                    break
                if row[0] not in self.pending and row[0] not in self.service.active:
                    self.pending.add(row[0])
                    self.pool.submit(self._task, row[0], row[1], row[2])

    def _task(self, mid: int, generation: int, due: str) -> None:
        try:
            self.service.run(mid, scheduled=True)
        except Exception:
            # A removed allowlist entry or broken check cannot starve later monitors.
            store = self.service.store
            with store.transaction() as db:
                if mid not in self.service.active:
                    db.execute(
                        """UPDATE monitors SET next_check=?, config=json_set(config,'$.last_check',NULL)
                           WHERE id=? AND generation=? AND next_check=?""",
                        (offset(utc(), 60), mid, generation, due),
                    )
            logging.warning(json.dumps({"event": "check_skipped", "monitor": mid}))
        finally:
            with self.service.store.lock:
                self.pending.discard(mid)
            self.refill.set()
