import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pulse.decision import offset, utc
from pulse.service import Service
from pulse.store import Store
from pulse.worker import deliver, settings


class Operations(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "db.sqlite"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.service = Service(self.store, ["example.org"])

    def test_revoking_host_also_blocks_source(self):
        mid = self.service.create(dict(name="Example", url="https://example.org/", repo="team/docs"))
        with patch("pulse.service.github.latest") as lookup, self.assertRaises(ValueError):
            Service(self.store, []).run(mid)
        lookup.assert_not_called()

    def test_opening_retry_cannot_follow_recovery(self):
        settings(self.store, {"email": "capture"})
        self.service.demo("advance")
        at = utc()
        with patch.object(Path, "write_bytes", side_effect=OSError()):
            self.assertTrue(deliver(self.store, at))
        self.service.demo("recover")
        self.assertFalse(deliver(self.store, offset(at, 5)))
        self.assertTrue(deliver(self.store, offset(at, 61)))
        self.assertTrue(deliver(self.store, offset(at, 62)))
        self.assertEqual([row["notification_id"] for row in self.store.export()["attempts"]], [1, 1, 2])

    def test_worker_discards_late_result_without_delaying_new_config(self):
        from pulse import probe
        from pulse.worker import Worker

        mid = self.service.create(dict(name="Example", url="https://example.org/", expected="rev1"))
        worker = Worker(self.service)
        before = self.store.get(mid)
        result = probe.check(probe.DEMO_URL, "rev1", fixture="match")

        def edit(*args, **kwargs):
            self.service.edit(mid, {"expected": "rev2"})
            return result

        with patch("pulse.service.probe.check", side_effect=edit), self.assertLogs(level="WARNING"):
            worker._task(mid, before["generation"], before["next_check"])
        self.assertLessEqual(self.store.get(mid)["next_check"], utc())
        self.assertTrue(worker.refill.is_set())
        self.assertEqual(self.store.export()["checks"], [])
        worker.pool.shutdown()

    def test_smtp_acceptance_and_uncertain_disconnect(self):
        from pulse import probe

        env = {
            "PULSE_ENABLE_SMTP": "yes",
            **{
                "PULSE_SMTP_" + k: "local@example.org"
                for k in ("HOST", "FROM", "TO", "USER", "PASSWORD")
            },
        }
        mid = self.service.create(
            dict(name="Example", url="https://example.org/", expected="rev1", failures=1, recoveries=1)
        )
        fail = probe.check(probe.DEMO_URL, "rev1", fixture="outage")
        up = probe.check(probe.DEMO_URL, "rev1", fixture="match")
        with (
            patch.dict(os.environ, env),
            patch("pulse.worker.smtplib.SMTP_SSL") as client,
            patch("pulse.service.probe.check", side_effect=[fail, up]),
        ):
            settings(self.store, {"email": "smtp"})
            client.return_value.quit.side_effect = ConnectionError()
            self.service.run(mid)
            self.assertTrue(deliver(self.store))
            self.service.run(mid)
            client.return_value.send_message.side_effect = TimeoutError()
            self.assertTrue(deliver(self.store))
            self.assertFalse(deliver(self.store, offset(utc(), 600)))
            self.assertEqual(client.return_value.send_message.call_count, 2)
            self.assertEqual(
                [r["state"] for r in self.store.export()["notifications"]], ["sent", "uncertain"]
            )

    def test_capture_expiry_and_delete(self):
        settings(self.store, {"email": "capture", "retention_days": 1})
        mid = self.service.demo("advance")
        deliver(self.store)
        self.assertTrue(self.store.mail_file(1).exists())
        self.service.delete(mid)
        self.assertFalse(self.store.mail_file(1).exists())
        self.service.demo("advance")
        deliver(self.store)
        self.store.cleanup(offset(utc(), 86401))
        self.assertFalse(list((self.root / "mail").glob("*.eml")))

    def test_restore_to_empty_instance_and_rehearse_upgrade_failure(self):
        self.service.demo("advance")
        self.store.close()
        backup = self.root / "safety.sqlite"
        restored = self.root / "clean" / "restored.sqlite"
        export = self.root / "data.json"

        def cli(*args, code=0):
            p = subprocess.run(
                [sys.executable, "-m", "pulse", *args],
                capture_output=True,
                env={**os.environ, "PYTHONUTF8": "1"},
            )
            self.assertEqual(p.returncode, code, p.stderr)

        cli("backup", backup, "--db", self.path)
        cli("backup", backup, "--db", self.path, code=2)
        bad = sqlite3.connect(self.path)
        bad.execute("PRAGMA user_version=999")
        bad.close()
        cli("cleanup", "--db", self.path, code=2)
        cli("restore", backup, "--db", restored)
        cli("restore", backup, "--db", restored, code=2)
        cli("export", export, "--db", restored)
        self.assertEqual(len(json.loads(export.read_text())["checks"]), 3)
        clean = Store(restored)
        try:
            Service(clean, []).demo("recover")
            self.assertIsNotNone(clean.export()["incidents"][0]["closed_at"])
        finally:
            clean.close()
