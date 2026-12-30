"""Scheduling-independent monitor, observation and incident operations."""

import json
import os
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit

from . import github, probe
from .decision import Record, age, decide, offset, utc
from .store import Store

DEFAULTS: Record = dict(
    name="",
    url="",
    mode="marker",
    expected="",
    repo="",
    environment="github-pages",
    interval_s=300,
    grace_s=600,
    timeout_s=8,
    retries=1,
    failures=2,
    recoveries=2,
    public=False,
)
LIMITS = dict(
    interval_s=(60, 86400),
    grace_s=(0, 86400),
    timeout_s=(1, 30),
    retries=(0, 2),
    failures=(1, 10),
    recoveries=(1, 10),
)
DEMO_REV = "b82f614"


def validate(fields: Record, hosts: list[str]) -> Record:
    if fields.keys() - DEFAULTS.keys():
        raise ValueError("Unsupported monitor option.")
    m = DEFAULTS | fields
    for k, (lo, hi) in LIMITS.items():
        if type(m[k]) is not int or not lo <= m[k] <= hi:
            raise ValueError(f"{k} must be an integer from {lo} to {hi}.")
    if type(m["public"]) is not bool:
        raise ValueError("Choose whether to share the name and summary.")
    for k in ("name", "url", "expected", "repo", "mode", "environment"):
        if not isinstance(m[k], str) or not m[k].isprintable() or m[k] != m[k].strip():
            raise ValueError(f"Invalid {k}.")
    if not (1 <= len(m["name"]) <= 60):
        raise ValueError("Enter a name up to 60 characters.")
    if m["public"] and ("://" in m["name"] or "@" in m["name"]):
        raise ValueError("Use a public display name without a URL or email.")
    m["url"] = probe.validate_url(m["url"], hosts)
    if m["mode"] not in {"marker", "file", "text", "health"}:
        raise ValueError("Unknown verification mode.")
    if not re.fullmatch(r"[A-Za-z0-9_. -]{1,64}", m["environment"]):
        raise ValueError("Invalid deployment environment.")
    if m["repo"]:
        github.validate(m["repo"], m["environment"])
        if not re.fullmatch(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}", m["repo"]) or m["mode"] not in (
            "marker",
            "file",
        ):
            raise ValueError("GitHub requires owner/repository and marker or file mode.")
        m["expected"] = ""
    elif m["mode"] == "health":
        m["expected"] = ""
    elif m["mode"] == "text":
        if not 1 <= len(m["expected"]) <= 160:
            raise ValueError("Enter 1–160 characters of public text.")
    elif not probe.REVISION.fullmatch(m["expected"]):
        raise ValueError(
            "Enter a public revision of 1–64 letters, numbers, dots, underscores or hyphens."
        )
    return m


class Service:
    def __init__(self, store: Store, hosts: list[str], *, desktop_hosts: Path | None = None):
        self.store, self.hosts = store, hosts
        self.desktop_hosts = desktop_hosts
        self.connection_lock = threading.Lock()
        self.active: set[int] = set()
        self.slots = threading.BoundedSemaphore(4)
        self.demo_lock = threading.Lock()

    def connect(self, fields: Record, host: str) -> int:
        """Only the desktop owner can extend the exact-host list after review."""
        if not isinstance(fields, dict) or not isinstance(fields.get("url"), str):
            raise ValueError("Enter a site URL.")
        if not host or urlsplit(fields["url"]).hostname != host:
            raise ValueError("Confirm the exact hostname.")
        with self.connection_lock:
            if host in self.hosts:
                return self.create(fields)
            if self.desktop_hosts is None:
                raise ValueError("This hostname is not approved in this workspace.")
            hosts = [*self.hosts, host]
            validate(fields, hosts)
            path = self.desktop_hosts
            temp = path.with_suffix(".tmp")
            temp.write_text(", ".join(hosts), encoding="utf8")
            temp.replace(path)
            self.hosts = hosts
            try:
                return self.create(fields)
            except Exception:
                self.hosts = hosts[:-1]
                temp.write_text(", ".join(self.hosts), encoding="utf8")
                temp.replace(path)
                raise

    def create(self, fields: Record, *, simulation: bool = False, at: str | None = None) -> int:
        now = at or utc()
        if simulation:
            m = DEFAULTS | dict(name="Portfolio", url=probe.DEMO_URL, expected=DEMO_REV)
        else:
            m = validate(fields, self.hosts)
        m.update(
            demo=simulation,
            fixture="stale" if simulation else None,
            created_at=now,
            paused=False,
            next_check=None if simulation else now,
            last_verified=None,
            deployed_at=now,
            source_state="success" if simulation else ("unknown" if m["repo"] else "manual"),
            source_detail="Simulated successful deployment" if simulation else "",
            source_id=0,
            last_check=None,
            bad=0,
            good=0,
            audit=None,
        )
        with self.store.transaction() as db:
            if db.execute("SELECT count(*) FROM monitors").fetchone()[0] >= 200:
                raise ValueError("This instance supports 200 monitors.")
            mid = self.store.save(m)
            if m["expected"]:
                db.execute(
                    "INSERT INTO deployments(monitor_id,revision,at,state) VALUES (?,?,?,?)",
                    (mid, m["expected"], now, m["source_state"]),
                )
            return mid

    def edit(self, mid: int, fields: Record) -> None:
        now = utc()
        with self.store.transaction() as db:
            m = self.store.get(mid)
            if m["demo"]:
                raise ValueError("Use the simulation controls.")
            merged = validate({k: m[k] for k in DEFAULTS} | fields, self.hosts)
            if merged["repo"] and (merged["repo"], merged["environment"]) == (
                m["repo"],
                m["environment"],
            ):
                merged["expected"] = m["expected"]
            if any(merged[k] != m[k] for k in ("url", "mode", "expected", "repo", "environment")):
                m.update(
                    last_verified=None,
                    bad=0,
                    good=0,
                    deployed_at=now,
                    source_id=0,
                    audit=None,
                    source_state="unknown" if merged["repo"] else "manual",
                    source_detail="",
                    last_check=None,
                )
                db.execute(
                    "INSERT INTO deployments(monitor_id,revision,at,state) VALUES (?,?,?,?)",
                    (mid, merged["expected"], now, m["source_state"]),
                )
                self._event(mid, now, "Target changed. Rechecking the updated deployment.")
            m.update(merged)
            m["next_check"] = None if m["paused"] else now
            self.store.save(m, changed=True)

    def pause(self, mid: int, paused: bool) -> None:
        with self.store.transaction():
            m = self.store.get(mid)
            if m["paused"] == paused:
                return
            m.update(paused=paused, next_check=None if paused or m["demo"] else utc(), bad=0, good=0)
            self.store.save(m, changed=True)
            self._event(mid, utc(), "Monitoring paused." if paused else "Monitoring resumed.")

    def delete(self, mid: int) -> None:
        with self.store.transaction() as db:
            self.store.get(mid)
            captures = [
                row[0]
                for row in db.execute(
                    "SELECT id FROM notifications WHERE monitor_id=? AND channel='capture'", (mid,)
                )
            ]
            db.execute("DELETE FROM monitors WHERE id=?", (mid,))
        for nid in captures:
            self.store.mail_file(nid).unlink(missing_ok=True)

    def _event(self, mid: int, at: str, text: str) -> None:
        self.store.db.execute(
            """INSERT INTO events(incident_id,at,message)
            SELECT id,?,? FROM incidents WHERE monitor_id=? AND closed_at IS NULL""",
            (at, text, mid),
        )

    def _source(self, m: Record, source: Record, at: str) -> None:
        if source["id"] and source["id"] < m["source_id"]:
            return
        m.update(source_state=source["state"], source_detail=source["detail"])
        if source["revision"] and source["id"] > m["source_id"]:
            when = source["deployed_at"] or at
            m.update(
                expected=source["revision"],
                source_id=source["id"],
                deployed_at=when,
                bad=0,
                good=0,
                last_verified=None,
            )
            self.store.db.execute(
                "INSERT INTO deployments(monitor_id,revision,at,state) VALUES (?,?,?,?)",
                (m["id"], m["expected"], when, "success"),
            )
            self._event(
                m["id"], at, "New successful deployment " + m["expected"] + ". Waiting for propagation."
            )

    def run(
        self, mid: int, *, at: str | None = None, scheduled: bool = False, audit: bool = False
    ) -> Record:
        with self.store.lock:
            m = self.store.get(mid)
            if m["paused"] or (scheduled and (not m["next_check"] or m["next_check"] > utc())):
                raise ValueError("Monitor paused or not due.")
            if mid in self.active or not self.slots.acquire(blocking=False):
                raise ValueError("A check is in progress. Try again shortly.")
            self.active.add(mid)
        try:
            if not m["demo"]:
                probe.validate_url(m["url"], self.hosts)
            if audit:
                if m["demo"]:
                    raise ValueError("Audits are for approved sites only.")
                from .audit import compare, run

                findings = run(m["url"], self.hosts)
                findings["Changes"] = compare(m["audit"], findings)
                with self.store.transaction():
                    if m["generation"] != self.store.get(mid)["generation"]:
                        raise ValueError("Configuration changed during audit.")
                    m["audit"] = findings
                    self.store.save(m)
                return findings
            source = None
            expected = m["expected"]
            if m["repo"]:
                source = github.latest(m["repo"], m["environment"], os.getenv("PULSE_GITHUB_TOKEN"))
                if source["id"] > m["source_id"] and source["revision"]:
                    expected = source["revision"]
            result = probe.check(
                m["url"],
                expected,
                mode=m["mode"],
                hosts=self.hosts,
                timeout=m["timeout_s"],
                retries=m["retries"],
                fixture=m["fixture"],
            )
            when = at or utc()
            with self.store.transaction():
                live = self.store.get(mid)
                if m["generation"] != live["generation"] or (
                    live["last_check"] and when < live["last_check"]
                ):
                    raise ValueError("Discarded obsolete check.")
                if source:
                    self._source(m, source, when)
                return self._record(m, result, when)
        finally:
            with self.store.lock:
                self.active.discard(mid)
                self.slots.release()

    def _record(self, m: Record, result: Record, at: str) -> Record:
        mid, db = m["id"], self.store.db
        opened = db.execute(
            "SELECT id FROM incidents WHERE monitor_id=? AND closed_at IS NULL", (mid,)
        ).fetchone()
        check, m["bad"], m["good"], edge = decide(m, result, at, bool(opened))
        gaps = max(0, int(age(at, m["next_check"]) // m["interval_s"])) if m["next_check"] else 0
        db.execute(
            "INSERT INTO checks(monitor_id,at,reach,gaps,data) VALUES (?,?,?,?,?)",
            (mid, at, check["reachability"], gaps, json.dumps(check)),
        )
        m["last_check"] = at
        m["next_check"] = None if m["demo"] else offset(at, m["interval_s"])
        if check["verdict"] == "verified":
            m["last_verified"] = at
        if edge == "opened":
            reason = "Deployment mismatch" if check["verdict"] == "mismatch" else "Site unreachable"
            db.execute(
                "INSERT INTO incidents(monitor_id,opened_at,reason) VALUES (?,?,?)", (mid, at, reason)
            )
            opened = db.execute("SELECT last_insert_rowid()").fetchone()
        if opened:
            message = f"HTTP {check['status'] or '—'} · {check['verdict']}"
            if m["mode"] in ("marker", "file"):
                message += f" · expected {m['expected'] or 'unknown'}, observed {check['observed'] or 'unknown'}"
            if edge == "resolved":
                message = "Recovered. " + message
            self._event(mid, at, message)
            if edge == "resolved":
                db.execute("UPDATE incidents SET closed_at=? WHERE id=?", (at, opened[0]))
            if edge:
                channel = self.store.value("email", "off")
                if m["demo"] and channel == "smtp":
                    channel = "off"
                db.execute(
                    """INSERT INTO notifications(monitor_id,incident_id,at,kind,channel,state,next_at,detail)
                          VALUES(?,?,?,?,?,?,?,?)""",
                    (
                        mid,
                        opened[0],
                        at,
                        edge,
                        channel,
                        "queued" if channel != "off" else "in-app",
                        at,
                        "In-app only" if channel == "off" else "Waiting for delivery",
                    ),
                )
        self.store.save(m)
        return check

    def demo(self, step: str) -> int:
        """Advance simulated observations. Clock is compressed, with no future timestamps."""
        with self.demo_lock:
            with self.store.transaction() as db:
                row = db.execute(
                    "SELECT id FROM monitors WHERE json_extract(config,'$.demo')=1"
                ).fetchone()
                if step in ("start", "reset") or not row:
                    if step not in ("start", "reset", "advance"):
                        raise ValueError("Start the demo first.")
                    if row:
                        self.delete(row[0])
                    mid = self.create({}, simulation=True, at=offset(utc(), -960))
                    self.run(mid, at=offset(self.store.get(mid)["deployed_at"], 5))
                    if step != "advance":
                        return mid
                else:
                    mid = row[0]
            fixtures = {"advance": "stale", "recover": "match", "missing": "missing", "outage": "outage"}
            if step not in fixtures:
                raise ValueError("Unknown simulation step.")
            with self.store.transaction():
                m = self.store.get(mid)
                m.update(fixture=fixtures[step], paused=False)
                self.store.save(m, changed=True)
            for i in range(1 if step == "missing" else 2):
                when = offset(m["deployed_at"], 610 + 300 * i) if step == "advance" else utc()
                if when <= m["last_check"]:
                    when = utc()
                self.run(mid, at=when)
            return mid
