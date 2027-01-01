"""Pulse 2.1 feature boundaries. All network I/O is simulated."""

import io
import tempfile
import zipfile
from datetime import timedelta
from pathlib import Path
from queue import Queue
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.utils.timezone import now

from pulse import probe

from . import channels, delivery, inspection, metrics, network, options, signals, worker
from .models import Alert, Incident, Job, Maintenance, Observation, Site, Window

HTML = """<!doctype html><html lang="en"><head><title>Studio</title>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"WebSite"}</script></head>
<body><h1>Studio</h1><img src="/a.png"><a href="/gone">Missing</a>
<a href="//other.invalid/ignore">out of scope</a><a href="/token?code=secret">private</a>
<a href="http://127.0.0.1">local</a><input><label for="name">Name</label><input id="name"></body></html>"""


class MonitoringTests(TestCase):
    def setUp(self):
        self.at = now().replace(microsecond=0)
        self.owner = User.objects.create(username="owner-fixture")
        self.client.force_login(self.owner)
        self.site = Site.objects.create(
            owner=self.owner,
            host="example.org",
            url="https://example.org/",
            proof_method="file",
            proof_due=self.at + timedelta(days=3),
            verified_at=self.at,
            next_due=self.at,
            public_name="Garden",
            public_key="status-fixture",
            expected="manual",
        )
        self.url = f"/sites/{self.site.pk}/"
        self.form = self.url + "monitoring/"
        Window.objects.create(site=self.site, start=self.at, seconds=900)
        self.sample = network.Sample(status=200, verdict="up", html=HTML, revision="a17c093", ms=182)

    def test_markup(self):
        page = inspection.Markup(HTML)
        self.assertFalse(page.rules()["structure"]["failed"])
        self.assertIn("1 unlabelled", page.rules()["access"]["evidence"])
        self.assertFalse(page.rules()["headings"]["failed"])
        self.assertTrue(
            inspection.Markup(HTML.replace("@type", "broken")).rules()["structure"]["failed"]
        )
        self.assertTrue(
            inspection.structured('{"@context":"https://schema.org","@graph":[{"@type":"Thing"}]}')
        )
        self.assertFalse(inspection.structured("[]"))

    def test_resource_scope(self):
        page = inspection.Markup(HTML)
        with patch(
            "pulse.probe.fetch", side_effect=[probe.Response("", 410, {}), probe.Response("", 404, {})]
        ) as fetch:
            rules, _ = inspection.resources(page, self.site)
        self.assertEqual(
            [c.args[0] for c in fetch.call_args_list],
            ["https://example.org/a.png", "https://example.org/gone"],
        )
        self.assertTrue(all(r["failed"] for r in rules.values()))
        self.assertTrue(all(c.kwargs["redirects"] == 0 for c in fetch.call_args_list))
        self.assertNotIn("secret", str(rules))
        with patch("pulse.probe.fetch", return_value=probe.Response("", 403, {})):
            self.assertIsNone(inspection.resources(page, self.site)[0]["links"]["failed"])

    def test_limits(self):
        page = inspection.Markup("".join(f'<a href="/{n}">test</a>' for n in range(70)))
        with patch("pulse.probe.fetch", return_value=probe.Response("", 200, {})) as fetch:
            results, _ = inspection.resources(page, self.site)
        self.assertEqual(fetch.call_count, 12)
        self.assertIsNone(results["links"]["failed"])

    def test_github_updates_on_success_no_repeated_grace(self):
        self.site.options = {"repo": "team/demo", "environment": "prod", "digits": 7}
        self.site.save()
        result = dict(
            revision="b82f614" + "1" * 33,
            state="success",
            detail="Confirmed",
            id=101,
            deployed_at=self.at.isoformat(),
        )
        with (
            patch("pulse.github.latest", return_value=result),
            patch("monitor.network.fetch", return_value=self.sample),
        ):
            worker.tick(self.at)
            worker.tick(self.at + timedelta(minutes=15))
        self.site.refresh_from_db()
        self.assertEqual(self.site.expected, "b82f614")
        self.assertEqual(self.site.grace_until, self.at + timedelta(minutes=10))
        self.assertEqual(
            list(Observation.objects.order_by("at").values_list("freshness", flat=True)),
            ["pending", "stale"],
        )
        signals.apply(self.site, {"github": dict(result, revision=None, state="unknown")}, None, self.at)
        self.assertEqual(self.site.expected, "b82f614")
        self.assertEqual(self.site.audit_set.filter(kind="release").count(), 1)

    def test_api_dns_expiry_incidents_and_recovery(self):
        self.site.options = options.options(
            {"dns": "on", "api": "/health", "field": "service.state", "value": "ready"}, self.site
        )
        self.site.save()
        with (
            patch("pulse.probe._resolve", side_effect=[["8.8.8.8"], ["1.1.1.1"], ["1.1.1.1"]]),
            patch(
                "pulse.probe.fetch",
                side_effect=[
                    probe.Response("", 200, {}, b'{"service":{"state":"wrong"}}'),
                    probe.Response("", 500, {}),
                    probe.Response("", 200, {}, b'{"service":{"state":"ready"}}'),
                ],
            ),
        ):
            for n in (1, 2, 40):
                sample = network.Sample(
                    status=200, expires=int((self.at + timedelta(days=n)).timestamp())
                )
                signals.apply(
                    self.site, signals.collect(self.site, sample, False, self.at), None, self.at
                )
        self.assertEqual(Incident.objects.count(), 3)
        self.assertEqual(Alert.objects.count(), 5)
        self.assertEqual(Incident.objects.get(closed_at=None).kind, "dns")
        self.client.post(self.form, {"action": "dns"})
        self.assertFalse(Incident.objects.filter(closed_at=None).exists())
        self.assertNotIn("wrong", str(self.site.signals))

    def test_site_ownership_and_ssrf(self):
        for bad in ("//other.invalid", "http://intranet", "/x?auth=a", "/a/%2e%2e/x", "/api#private"):
            with self.assertRaises(ValueError):
                options.options({"api": bad}, self.site)
        self.assertContains(self.client.get(self.form), "Save monitoring")
        self.client.force_login(User.objects.create(username="other"))
        for suffix in ("monitoring/", "week/", "snapshot/", "screens/baseline/", "screens/capture/"):
            self.assertEqual(self.client.get(self.url + suffix).status_code, 404)
        self.assertEqual(self.client.post(self.form, {"action": "options"}).status_code, 404)

    def test_settings_and_maintenance(self):
        self.client.post(
            self.form, {"action": "options", "dns": "on", "api": "/status", "code": "204", "links": "on"}
        )
        self.site.refresh_from_db()
        self.assertEqual(self.site.expected, "manual")
        self.assertEqual(self.site.options["api"], "https://example.org/status")
        start = self.at + timedelta(minutes=14)
        end = self.at + timedelta(minutes=31)
        form = {
            "action": "schedule",
            "start": start.strftime("%Y-%m-%dT%H:%M"),
            "end": end.strftime("%Y-%m-%dT%H:%M"),
        }
        self.client.post(self.form, form)
        self.client.post(self.form, form)
        self.assertEqual(Maintenance.objects.count(), 1)
        with patch("monitor.network.fetch") as fetch:
            self.assertEqual(worker.tick(self.at + timedelta(minutes=15)), 0)
            fetch.assert_not_called()
        self.assertEqual(
            metrics.summary(self.site, self.at + timedelta(minutes=16))["health"], "maintenance"
        )
        self.assertEqual(metrics.expected_slots(self.site, self.at, self.at + timedelta(minutes=45)), 2)
        self.client.post(self.form, {"action": "cancel", "window": Maintenance.objects.get().pk})
        self.assertFalse(Maintenance.objects.exists())

    def test_delivery_redacts_and_deduplicates(self):
        token = "123456789:" + "a" * 32
        hook = "https://discord.com/api/webhooks/" + "1" * 19 + "/" + "b" * 60
        with (
            tempfile.TemporaryDirectory() as tmp,
            override_settings(HOME=Path(tmp)),
            patch("monitor.channels.DESKTOP", Queue()),
            patch("monitor.channels.post", return_value=True) as send,
        ):
            self.client.post(
                self.form,
                {
                    "action": "channels",
                    "desktop": "on",
                    "use_discord": "on",
                    "use_telegram": "on",
                    "telegram": token,
                    "chat": "-100123",
                    "discord": hook,
                },
            )
            self.site.refresh_from_db()
            for _ in range(2):
                signals.event(self.site, "certificate", True, self.at)
                delivery.deliver(self.at)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(
                {call.args[0] for call in send.call_args_list}, {"discord.com", "api.telegram.org"}
            )
            self.assertIn("Certificate", channels.DESKTOP.get_nowait())
            self.assertNotIn(token, str(Alert.objects.get().log))
            for url in (self.form, self.url + "export/", "/export/"):
                body = self.client.get(url).content
                self.assertNotIn(token.encode(), body)
                self.assertNotIn(hook.encode(), body)
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(self.form, {"action": "channels"})
            self.assertFalse(channels.path_for(self.site).exists())
        with self.assertRaises(ValueError):
            channels.endpoints({"discord": "https://other.invalid/api/webhooks/1/2"}, True, False)

    def test_reports_and_public_allowlist(self):
        self.assertContains(self.client.get(self.url + "week/"), "WEEKLY HEALTH")
        data = self.client.get(self.url + "snapshot/")
        with zipfile.ZipFile(io.BytesIO(data.content)) as archive:
            self.assertEqual(set(archive.namelist()), {"README.md", "index.html", "badge.svg"})
            self.assertIn(b"Garden", archive.read("index.html"))
            self.assertNotIn(b"example.org", archive.read("index.html"))
            self.assertNotIn(b"owner-fixture", archive.read("index.html"))
        badge = "/status/status-fixture/badge.svg"
        self.assertContains(Client().get(badge), "<svg")
        self.client.post(self.url + "revoke/")
        self.assertEqual(Client().get(badge).status_code, 404)
        self.assertEqual(self.client.get(self.url + "snapshot/").status_code, 404)

    def test_lab_baseline_and_privacy(self):
        self.site.options = {"lab": True}
        self.site.save()
        for x in (1, 2):
            png = b"png" + bytes([x])
            data = {
                "lab": {"png": png, "metrics": {"change": None if x == 1 else 4}},
                "rules": {"visual": inspection.rule("visual", x == 2, "diff")},
            }
            signals.apply(self.site, data, {}, self.at)
        self.assertNotEqual(self.site.capture, self.site.baseline)
        self.assertEqual(self.client.get(self.url + "screens/capture/").content, png)
        self.client.post(self.form, {"action": "baseline"})
        self.site.refresh_from_db()
        self.assertEqual(self.site.capture, self.site.baseline)
        self.assertFalse(Incident.objects.filter(closed_at=None).exists())

    def test_late_results_do_not_cross_ownership(self):
        job = Job.objects.create(
            site=self.site,
            generation=1,
            kind="manual",
            slot=self.at,
            lease_until=self.at + timedelta(minutes=1),
        )
        Site.objects.filter(pk=self.site.pk).update(verified_at=None)
        self.assertFalse(
            worker.finish(job, self.at, self.sample, extra={"checks": {"dns": (True, "changed")}})
        )
        self.assertFalse(Incident.objects.exists())
