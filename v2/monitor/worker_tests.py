"""Deterministic clock and network integration tests. No production destinations."""

import os
import smtplib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import connections
from django.test import TransactionTestCase, override_settings

from . import delivery, metrics, network, worker
from .models import Alert, Audit, Finding, Incident, Job, Observation, Runtime, Site, Window

DAY = timedelta(days=1)
STEP = timedelta(minutes=15)
AT = datetime(2026, 1, 1, tzinfo=UTC)
DOC = "<html><head>{}</head><body>Portfolio</body></html>"


def up(revision: str = "rev2", title: str = "", ms: int = 90) -> network.Sample:
    page = DOC.format(f"<title>{title}</title>" if title else "")
    return network.Sample(status=200, verdict="up", revision=revision, html=page, ms=ms, size=len(page))


DOWN = network.Sample(status=503, error="HTTP error", verdict="down", ms=450)


@override_settings(
    INTERVAL=900, CHECK_CAP=7500, RETENTION_DAYS=7, AUDITS_ENABLED=True, AUDIT_INTERVAL=86400
)
class WorkerTests(TransactionTestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"PULSE_V2_SMTP": "off"})
        env.start()
        self.addCleanup(env.stop)
        self.site = Site.objects.create(
            owner=User.objects.create(username="test-user"),
            url="https://example.org/",
            host="example.org",
            verified_at=AT,
            proof_due=AT + 10 * DAY,
            proof_method="file",
            proof_token="fixture",
            next_due=AT,
            next_audit=AT + DAY,
            expected="rev2",
            paused=False,
        )
        Window.objects.create(site=self.site, start=AT, seconds=900)
        self.fetch = patch.object(network, "fetch", return_value=up()).start()
        self.verify = patch.object(network, "verify", return_value=True).start()
        self.addCleanup(patch.stopall)

    def run_at(self, index: int, result: network.Sample = DOWN) -> None:
        self.fetch.return_value = result
        self.assertEqual(worker.tick(AT + STEP * index), 1)

    def test_grace_stale_unverified_recovery_and_intentional_rollback(self):
        Site.objects.update(grace_until=AT + STEP)
        for n, rev in enumerate(("old", "old", "old", "", "rev2", "rev2")):
            self.run_at(n, up(rev))
        self.assertEqual(
            list(Observation.objects.order_by("at").values_list("freshness", flat=True)),
            ["pending", "stale", "stale", "unverified", "verified", "verified"],
        )
        incident = Incident.objects.get(kind="release")
        self.assertEqual((incident.opened_at, incident.closed_at), (AT + 2 * STEP, AT + 5 * STEP))
        self.assertEqual(
            list(Alert.objects.order_by("id").values_list("event", flat=True)), ["opened", "resolved"]
        )
        Site.objects.update(expected="old")
        self.run_at(6, up("old"))
        self.assertEqual(Observation.objects.get(at=AT + STEP * 6).freshness, "verified")
        self.assertEqual(Incident.objects.count(), 1)

    def test_incident_channels_are_independent_and_missing_breaks_streaks(self):
        for n, value in enumerate((up("old"), up("old"), DOWN, DOWN, up(), up(""), up(), up())):
            self.run_at(n, value)
        self.assertEqual(Incident.objects.get(kind="availability").closed_at, AT + STEP * 5)
        self.assertEqual(Incident.objects.get(kind="release").closed_at, AT + STEP * 7)
        self.assertEqual(Alert.objects.filter(error="", attempts=1).count(), 4)
        self.assertEqual(worker.tick(AT + STEP * 7), 0)
        self.assertEqual(Observation.objects.count(), 8)

    def test_manual_not_scheduled_and_skipped_slot_breaks_streak(self):
        self.run_at(0)
        self.enqueue("manual", AT + timedelta(minutes=1))
        worker.tick(AT + timedelta(minutes=1))
        self.run_at(3)
        self.assertFalse(Incident.objects.exists())
        self.run_at(4)
        self.assertEqual(Incident.objects.count(), 1)
        self.site.refresh_from_db()
        stats = metrics.summary(self.site, AT + 4 * STEP)
        self.assertEqual((stats["expected"], stats["gaps"], stats["coverage"]), (5, 2, 60))
        self.assertEqual((stats["eligible"], stats["availability"]), (4, 0))

    def test_eligible_denominator_and_pause_boundaries(self):
        self.assertIsNone(metrics.summary(self.site, AT)["availability"])
        self.run_at(0, up())
        self.run_at(1, network.Sample(status=429, verdict="limited"))
        self.run_at(2, network.Sample(status=403, verdict="denied"))
        self.run_at(3)
        self.site.refresh_from_db()
        stats = metrics.summary(self.site, AT + 3 * STEP)
        self.assertEqual((stats["availability"], stats["coverage"], stats["health"]), (50, 50, "down"))
        self.assertEqual(
            metrics.summary(self.site, AT + 3 * STEP + timedelta(seconds=61))["health"], "unknown"
        )
        Window.objects.update(end=AT + 4 * STEP)
        Window.objects.create(site=self.site, start=AT + 8 * STEP, seconds=900)
        self.assertEqual(metrics.expected_slots(self.site, AT + STEP, AT + 10 * STEP), 6)

    def enqueue(self, kind: str, at: datetime) -> Job:
        return Job.objects.create(site=self.site, generation=self.site.generation, kind=kind, slot=at)

    def test_verified_fix_regression_timeout_keeps_last_failure(self):
        Site.objects.update(next_due=AT + DAY)
        for i, sample in enumerate(
            [up(), up(title="Garden notes"), up(), network.Sample(error="timeout"), up(title="Restored")]
        ):
            at = AT + timedelta(minutes=10 * i)
            self.fetch.return_value = sample
            self.enqueue("manual" if i else "first", at)
            self.assertEqual(worker.tick(at), 1)
            finding = Finding.objects.get(rule="title")
            self.assertEqual(
                finding.state, ["open", "resolved", "regressed", "inconclusive", "resolved"][i]
            )
            if i == 1:
                self.assertEqual(finding.before["at"], AT.isoformat())
                self.assertIn("Garden notes", finding.after["evidence"])
            if i >= 3:
                self.assertEqual(finding.before["at"], (AT + timedelta(minutes=20)).isoformat())
                self.assertTrue(finding.before["failed"])
        self.assertEqual(Audit.objects.count(), 5)
        self.assertEqual(Finding.objects.filter(rule="title").count(), 1)

    def test_audits_respect_exclusions_and_frozen_timings(self):
        due = AT + 5 * STEP + timedelta(seconds=1)
        Site.objects.update(exclusions=["title"], next_audit=due)
        for n, elapsed in enumerate((100, 120, 110, 420, 420, 430)):
            self.run_at(n, up(ms=elapsed))
        self.fetch.return_value = up(ms=450)
        self.assertEqual(worker.tick(due), 1)
        self.assertEqual(worker.tick(due), 0)
        self.assertEqual(Finding.objects.get(rule="slowdown").state, "open")
        self.assertFalse(Finding.objects.filter(rule="title").exists())

    def test_lost_proof_revokes_publishing_and_never_fetches_the_page(self):
        Site.objects.update(proof_due=AT, public_key="private-test")
        Incident.objects.create(site=self.site, kind="availability", shared=True)
        self.enqueue("manual", AT)
        self.verify.return_value = False
        self.assertEqual(worker.tick(AT), 1)
        self.verify.assert_called_once_with("example.org", "file", "fixture")
        self.fetch.assert_not_called()
        self.site.refresh_from_db()
        self.assertIsNone(self.site.verified_at)
        self.assertIsNone(self.site.public_key)
        self.assertFalse(Incident.objects.get().shared)
        self.assertTrue(self.site.paused)
        self.assertFalse(Job.objects.filter(done_at=None).exists())
        self.assertEqual(Window.objects.get().end, AT)

    def test_due_proof_rechecked_before_check_after_restart(self):
        Site.objects.update(proof_due=AT, proof_method="dns")
        self.assertEqual(worker.tick(AT), 1)
        self.verify.assert_called_once_with("example.org", "dns", "fixture")
        self.fetch.assert_not_called()
        connections.close_all()
        self.run_at(0, up())
        self.assertEqual(Observation.objects.count(), 1)

    def test_cancelled_renewal_is_requeued_after_settings_change(self):
        self.enqueue("proof", AT)
        stale = worker.claim(AT)
        Job.objects.update(done_at=AT, error="cancelled")
        Site.objects.update(proof_due=AT, generation=self.site.generation + 1)
        self.assertEqual(worker.tick(AT), 1)
        self.assertFalse(worker.finish(stale, AT, verified=False))
        self.assertGreater(Site.objects.get().proof_due, AT)

    def test_exact_seven_day_window_excludes_left_endpoint(self):
        self.assertEqual(metrics.summary(self.site, AT + 7 * DAY)["expected"], 7 * 96)

    def test_deleting_site_inflight_prevents_writes_or_alerts(self):
        self.enqueue("first", AT)
        running = worker.claim(AT)
        self.site.delete()
        self.assertFalse(worker.finish(running, AT, DOWN))
        for model in (Job, Observation, Incident, Alert, Window, Finding, Audit):
            self.assertFalse(model.objects.exists())

    def test_alarm_recipient_cannot_redirect_to_private_address(self):
        with (
            patch("socket.getaddrinfo", return_value=[(0, 0, 0, "", ("10.1.2.3", 465))]),
            patch("socket.socket") as sock,
        ):
            with self.assertRaises(ValueError):
                delivery._PinnedSMTP("smtp.example.org")
            sock.assert_not_called()

    def test_failed_last_attempt_cannot_be_overtaken_by_recovery(self):
        incident = Incident.objects.create(site=self.site, kind="availability")
        Alert.objects.create(
            site=self.site,
            incident=incident,
            event="opened",
            created_at=AT,
            error="sending",
            attempts=3,
            next_at=AT + STEP,
        )
        Alert.objects.create(site=self.site, incident=incident, event="resolved", created_at=AT)
        self.assertFalse(delivery.deliver(AT))
        self.assertTrue(delivery.deliver(AT + STEP))
        self.assertEqual(Alert.objects.get(event="opened").error, "uncertain")

    def test_crash_reclaim_single_commit_and_inflight_invalidation(self):
        self.enqueue("first", AT)
        old = worker.claim(AT)
        self.assertIsNone(worker.claim(AT))
        later = AT + worker.LEASE
        active = worker.claim(later)
        self.assertEqual(active.attempts, 2)
        self.assertFalse(worker.finish(old, later, DOWN))
        self.assertTrue(worker.finish(active, later, up()))
        self.assertFalse(worker.finish(active, later, up()))
        self.assertEqual(Observation.objects.count(), 1)
        self.enqueue("manual", later)
        manual = worker.claim(later)
        Site.objects.update(generation=self.site.generation + 1)
        self.assertFalse(worker.finish(manual, later, DOWN))
        self.assertEqual(Observation.objects.count(), 1)

    def test_two_workers_cannot_claim_same_slot(self):
        self.enqueue("first", AT)
        barrier = Barrier(2)

        def attempt():
            try:
                barrier.wait(timeout=10)
                return worker.claim(AT)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            claims = list(pool.map(lambda _: attempt(), range(2)))
        self.assertEqual(sum(claim is not None for claim in claims), 1)
        self.assertEqual(Job.objects.get().attempts, 1)

    def test_runner_exception_is_not_a_site_outage_and_is_redacted(self):
        self.fetch.side_effect = RuntimeError("sensitive")
        self.run_at(0)
        self.run_at(1)
        self.assertEqual(Observation.objects.filter(verdict="unknown", error="runner error").count(), 2)
        self.assertFalse(Incident.objects.exists())

    def test_halt_limit_recovery_and_safety_margin(self):
        state = Runtime.objects.create(pk=1, halted=True, check_day=AT.date())
        self.assertEqual(worker.tick(AT), 0)
        self.assertFalse(metrics.admitting(AT))
        self.assertEqual(metrics.check_limit(), 5250)
        for count, expected in ((4988, "limited"), (5145, "closed"), (5250, "deferred")):
            state.halted, state.checks = False, count
            state.save()
            self.assertEqual(metrics.pressure(state, AT), expected)
        self.assertEqual(worker.tick(AT), 0)
        self.fetch.assert_not_called()
        self.assertEqual(Runtime.objects.get().warning_at, AT)
        self.assertEqual(worker.tick(AT + DAY), 2)
        self.assertEqual(Runtime.objects.get().checks, 2)
        self.assertTrue(metrics.admitting(AT + DAY))
        self.assertEqual(Observation.objects.filter(scheduled=True).count(), 1)

    def test_retention_keeps_current_open_incident_and_drops_old_samples(self):
        self.run_at(0)
        self.run_at(1)
        self.assertGreater(worker.cleanup(AT + 8 * DAY), 0)
        self.assertFalse(Observation.objects.exists())
        self.assertFalse(Job.objects.exists())
        self.assertFalse(Alert.objects.exists())
        self.assertIsNone(Incident.objects.get().closed_at)
        Incident.objects.update(closed_at=AT + STEP * 2)
        worker.cleanup(AT + 8 * DAY)
        self.assertFalse(Incident.objects.exists())

    def test_ordered_retries_and_no_unbounded_attempts(self):
        incident = Incident.objects.create(site=self.site, kind="availability", opened_at=AT)
        for event in ("opened", "resolved"):
            Alert.objects.create(site=self.site, incident=incident, event=event, created_at=AT)
        with patch.object(delivery, "_send", side_effect=OSError("sensitive")):
            for seconds in (0, 60, 180):
                self.assertTrue(delivery.deliver(AT + timedelta(seconds=seconds)))
                if seconds < 180:
                    self.assertFalse(delivery.deliver(AT + timedelta(seconds=seconds)))
        self.assertTrue(delivery.deliver(AT + timedelta(seconds=181)))
        failed = Alert.objects.get(event="opened")
        self.assertEqual((failed.attempts, failed.error), (3, "failed"))
        self.assertEqual([x["outcome"] for x in failed.log], ["retry", "retry", "failed"])
        self.assertFalse(delivery.deliver(AT + DAY))

    def test_operator_smtp_uses_only_fixed_values_and_ambiguous_delivery_is_not_retried(self):
        incident = Incident.objects.create(site=self.site, kind="release", opened_at=AT)
        alert = Alert.objects.create(site=self.site, incident=incident, event="opened", created_at=AT)
        env = {
            "PULSE_V2_SMTP": "yes",
            **{
                "PULSE_V2_SMTP_" + name: "fixture" for name in ("HOST", "TO", "FROM", "USER", "PASSWORD")
            },
        }
        with patch.dict(os.environ, env), patch.object(delivery, "_PinnedSMTP") as relay:
            client = relay.return_value
            client.send_message.side_effect = smtplib.SMTPServerDisconnected()
            self.assertTrue(delivery.deliver(AT))
            self.assertFalse(delivery.deliver(AT + DAY))
            payload = str(client.send_message.call_args.args[0])
            self.assertNotIn(self.site.host, payload)
        alert.refresh_from_db()
        self.assertEqual(alert.error, "uncertain")
