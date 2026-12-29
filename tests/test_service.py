import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from pulse import probe
from pulse.decision import offset, utc
from pulse.server import dispatch
from pulse.service import Service
from pulse.store import Store
from pulse.views import snapshot
from pulse.worker import Worker, deliver, settings

TARGET = dict(name="Docs", url="https://example.org/docs/", expected="rev2", grace_s=0)


def outcome(mode):
    return probe.check(probe.DEMO_URL, "rev2", fixture=mode)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.file = Path(self.folder.name) / "test.db"
        self.start()
        self.addCleanup(lambda: self.app.store.close())

    def start(self):
        self.app = Service(Store(self.file), ["example.org"])
        self.store = self.app.store

    def current(self):
        return snapshot(self.app)["monitors"][0]

    def test_stale_demo_restart_and_recovery(self):
        mid = self.app.demo("start")
        self.assertEqual(self.current()["latest"]["verdict"], "pending")
        self.app.demo("advance")
        m = self.current()
        self.assertEqual([c["verdict"] for c in m["checks"]], ["mismatch", "mismatch", "pending"])
        self.assertEqual(m["latest"]["status"], 200)
        self.assertNotEqual(m["latest"]["observed"], m["expected"])
        self.store.close()
        self.start()
        self.app.run(mid)
        self.assertEqual(len(self.current()["incidents"]), 1)
        self.app.demo("recover")
        self.app.demo("recover")
        self.assertTrue(self.current()["incidents"][0]["closed_at"])
        self.assertEqual(len(self.store.export()["notifications"]), 2)
        self.app.demo("missing")
        self.assertEqual(self.current()["latest"]["verdict"], "unverified")
        self.assertEqual(len(self.current()["incidents"]), 1)

    def test_outage_capture_unknown_interrupts_recovery(self):
        settings(self.store, {"email": "capture"})
        mid = self.app.demo("start")
        self.app.demo("outage")
        self.app.demo("outage")
        self.assertTrue(deliver(self.store))
        self.assertFalse(deliver(self.store))
        match, missing = outcome("match"), outcome("missing")
        with patch("pulse.service.probe.check", side_effect=[match, missing, match, match]):
            for _ in range(3):
                self.app.run(mid)
            self.assertIsNone(self.current()["incidents"][0]["closed_at"])
            self.app.run(mid)
        self.assertTrue(deliver(self.store))
        self.assertEqual(len(list((self.file.parent / "mail").glob("*.eml"))), 2)
        self.assertEqual([r["outcome"] for r in self.store.export()["attempts"]], ["captured"] * 2)

    def test_notification_failure_bounded_persistent(self):
        settings(self.store, {"email": "capture"})
        self.app.demo("advance")
        at = utc()
        with patch.object(Path, "write_bytes", side_effect=OSError("secret")):
            for seconds in (0, 61, 182):
                self.assertTrue(deliver(self.store, offset(at, seconds)))
        self.assertFalse(deliver(self.store, offset(at, 1000)))
        row = snapshot(self.app)["notifications"][0]
        self.assertEqual((row["attempts"], row["state"]), (3, "failed"))
        self.assertNotIn("secret", json.dumps(self.store.export()))
        self.assertEqual(len(self.current()["incidents"]), 1)

    def test_smtp_disabled_and_never_used_by_demo(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            settings(self.store, {"email": "smtp"})
        with (
            patch("pulse.worker.smtp_ready", return_value=True),
            patch("pulse.worker.smtplib.SMTP_SSL") as smtp,
        ):
            settings(self.store, {"email": "smtp"})
            self.app.demo("advance")
            self.assertFalse(deliver(self.store))
            smtp.assert_not_called()

    def test_cancel_queue_when_opt_out(self):
        settings(self.store, {"email": "capture"})
        self.app.demo("advance")
        settings(self.store, {"email": "off"})
        self.assertFalse(deliver(self.store))
        self.assertEqual(snapshot(self.app)["notifications"][0]["state"], "cancelled")

    def test_worker_pause_resume_and_stale(self):
        mid = self.app.create(TARGET)
        self.app.pause(mid, True)
        self.assertIsNone(self.current()["next_check"])
        with self.assertRaises(ValueError):
            self.app.run(mid)
        worker = Worker(self.app)
        self.app.pause(mid, False)
        with patch("pulse.service.probe.check", return_value=outcome("match")):
            worker.start()
            try:
                for _ in range(150):
                    if self.current()["latest"]:
                        break
                    time.sleep(0.02)
                self.assertEqual(self.current()["latest"]["verdict"], "verified")
                self.assertFalse(self.current()["stale"])
                self.assertTrue(snapshot(self.app, now=offset(utc(), 20))["worker"]["stale"])
            finally:
                worker.close()
        self.assertTrue(self.current()["stale"])

    def test_restart_downtime_gaps_and_uptime(self):
        t = offset(utc(), -1800)
        mid = self.app.create(TARGET, at=t)
        responses = [outcome("match"), outcome("outage")]
        with patch("pulse.service.probe.check", side_effect=responses):
            self.app.run(mid, at=t)
            self.store.close()
            self.start()
            self.app.run(mid, at=offset(t, 1800))
        self.assertEqual(self.current()["gaps"], 5)
        self.assertEqual(self.current()["uptime"], 50)
        self.assertEqual(self.store.cleanup(offset(utc(), 31 * 86400)), 2)
        self.assertIsNone(self.current()["latest"])

    def test_github_order_unavailable_and_new_revision(self):
        mid = self.app.create(TARGET | {"repo": "org/site"})

        def source(n, state="success"):
            return dict(
                id=n,
                state=state,
                revision=str(n) * 40 if n else None,
                deployed_at=offset(utc(), -600),
                detail="offline stub",
            )

        stale, up = outcome("stale"), outcome("match")
        with (
            patch(
                "pulse.service.github.latest",
                side_effect=[
                    source(2),
                    source(2),
                    source(1),
                    source(3),
                    source(0, "unknown"),
                    source(3),
                    source(3),
                ],
            ),
            patch("pulse.service.probe.check", side_effect=[stale] * 4 + [up] * 3),
        ):
            for _ in range(3):
                self.app.run(mid)
            self.assertEqual(self.current()["expected"], "2" * 40)
            self.assertEqual(len(self.current()["deployments"]), 1)
            self.app.run(mid)
            self.assertEqual(self.current()["expected"], "3" * 40)
            self.assertEqual(len(self.current()["incidents"]), 1)
            unavailable = self.app.run(mid)
            self.assertEqual((unavailable["verdict"], unavailable["reachability"]), ("unverified", "up"))
            self.app.run(mid)
            self.assertIsNone(self.current()["incidents"][0]["closed_at"])
            self.app.run(mid)
            self.assertTrue(self.current()["incidents"][0]["closed_at"])

    def test_rollback_and_confirmed_delete_cascade(self):
        mid = self.app.create(TARGET)
        with patch("pulse.service.probe.check", return_value=outcome("stale")):
            self.app.run(mid)
            self.app.run(mid)
        self.app.edit(mid, {"expected": "a17c093"})
        rolled_back = outcome("match") | {"observed": "a17c093"}
        with patch("pulse.service.probe.check", return_value=rolled_back):
            self.app.run(mid)
            self.app.run(mid)
        self.assertTrue(self.current()["incidents"][0]["closed_at"])
        self.assertEqual(self.current()["deployments"][0]["revision"], "a17c093")
        path = f"/api/monitors/{mid}/delete"
        with self.assertRaises(ValueError):
            dispatch(self.app, path, {})
        dispatch(self.app, path, {"confirm": True})
        self.assertFalse(any(self.store.export().values()))

    def test_midflight_edit_discards_old_result_no_overlap(self):
        mid = self.app.create(TARGET)
        result = outcome("match")

        def intervene(*a, **kw):
            with self.assertRaisesRegex(ValueError, "in progress"):
                self.app.run(mid)
            self.app.edit(mid, {"expected": "new"})
            return result

        with (
            patch("pulse.service.probe.check", side_effect=intervene),
            self.assertRaisesRegex(ValueError, "obsolete"),
        ):
            self.app.run(mid)
        self.assertFalse(self.current()["checks"])
        self.assertEqual(self.current()["expected"], "new")

    def test_public_allowlist_stale_and_diagnostics(self):
        mid = self.app.create(TARGET)
        self.assertEqual(snapshot(self.app, True), {"sites": []})
        self.app.edit(mid, {"public": True})
        self.store.set_value("heartbeat", utc())
        with patch("pulse.service.probe.check", return_value=outcome("stale")):
            self.app.run(mid)
            self.app.run(mid)
        public = snapshot(self.app, True)
        self.assertEqual(public["sites"][0]["status"], "mismatch")
        self.assertEqual(public["sites"][0]["incidents"][0]["summary"], "Deployment mismatch")
        for secret in ("rev2", "example.org", "a17c093", "latency", "events", "evidence"):
            self.assertNotIn(secret, json.dumps(public))
        self.assertEqual(snapshot(self.app, True, offset(utc(), 20))["sites"][0]["status"], "unknown")

    def test_audit_snapshots(self):
        mid = self.app.create(TARGET)
        with patch("pulse.audit.run", side_effect=[{"Title": "A"}, {"Title": "B"}]):
            self.app.run(mid, audit=True)
            self.app.run(mid, audit=True)
        self.assertIn("Title", self.current()["audit"]["Changes"])
        self.assertFalse(self.current()["checks"])

    def test_backup_failed_upgrade_rollback(self):
        self.app.demo("advance")
        target = self.file.with_name("safe.db")
        self.store.backup(target)
        with self.store.transaction() as db:
            db.execute("PRAGMA user_version=999")
        self.store.close()
        with self.assertRaisesRegex(ValueError, "newer"):
            Store(self.file)
        restored = Store(target)
        try:
            self.assertEqual(len(restored.export()["incidents"]), 1)
        finally:
            restored.close()

    def test_limits(self):
        for field, value in [
            ("name", ""),
            ("url", "https://example.org/?token=s"),
            ("interval_s", 1),
            ("public", 1),
            ("mode", "bad"),
            ("repo", "x/.."),
            ("timeout_s", False),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.app.create(TARGET | {field: value})

    def test_pages_id_monitor_source_and_legacy_upgrade(self):
        mid = self.app.create(TARGET | {"repo": "org/site"})
        with self.store.transaction() as db:
            db.execute("UPDATE monitors SET config=json_remove(config,'$.pages_workflow')")
        self.assertEqual(self.current()["pages_workflow"], "")
        source = dict(id=5, state="success", revision="a" * 40, deployed_at=utc(), detail="source")
        body = b'<head><meta name="pulse-revision" content="pages-7-1"></head>'
        response = probe.Response(TARGET["url"], 200, {"content-type": "text/html"}, body)
        with (
            patch("pulse.service.github.latest", return_value=source) as latest,
            patch.object(probe, "fetch", return_value=response),
        ):
            for _ in range(2):
                self.assertEqual(self.app.run(mid)["verdict"], "unverified")
            self.assertFalse(self.current()["incidents"])
            self.app.edit(mid, {"pages_workflow": "deploy.yml"})
            self.assertEqual(self.current()["expected"], "")
            source.update(revision="pages-7-1")
            self.assertEqual(self.app.run(mid)["verdict"], "verified")
            self.assertEqual(latest.call_args.kwargs["pages_workflow"], "deploy.yml")
            source.update(id=6, revision="pages-8-1")
            for _ in range(2):
                self.assertEqual(self.app.run(mid)["verdict"], "mismatch")
            self.assertEqual(len(self.current()["incidents"]), 1)
            source.update(id=0, state="unknown", revision=None)
            self.assertEqual(self.app.run(mid)["verdict"], "unverified")
            self.assertIsNone(self.current()["incidents"][0]["closed_at"])

    def test_pages_workflow_requires_marker_and_repo(self):
        for change in (
            {},
            {"repo": "org/site", "mode": "file"},
            {"repo": "org/site", "pages_workflow": "../deploy.yml"},
        ):
            with self.assertRaises(ValueError):
                self.app.create(TARGET | {"pages_workflow": "deploy.yml"} | change)

    @unittest.skipIf(os.name == "nt", "Unix permissions")
    def test_database_and_backup_are_private(self):
        backup = self.file.with_suffix(".copy")
        self.store.backup(backup)
        for f in (self.file, backup):
            self.assertEqual(f.stat().st_mode & 0o077, 0)
