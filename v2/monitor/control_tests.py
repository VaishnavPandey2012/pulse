"""End-to-end Django security and ownership tests on a temporary file database."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils.timezone import now

from . import network, sites, worker
from .models import Audit, Finding, Incident, Job, Observation, Runtime, Site, Window

PASSWORD = "Fixture password for isolated tests 74"
URL = "https://portfolio.example.org/work/"
FAST = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@override_settings(PASSWORD_HASHERS=FAST, REGISTRATION=True)
class IdentityTests(TestCase):
    def setUp(self):
        self.user = {"username": "tester", "password": PASSWORD}

    def test_recovery_is_single_use_and_ends_sessions(self):
        response = self.client.post("/register/", self.user)
        code = response.context["code"]
        other = Client()
        data = {**self.user, "code": code, "password": "Another-fixture_789"}
        new = other.post("/recover/", data)
        self.assertNotEqual(new.context["code"], code)
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertEqual(self.client.post("/recover/", data).status_code, 400)
        self.assertEqual(other.get("/").status_code, 200)
        self.assertEqual(self.client.post("/login/", self.user).status_code, 400)
        self.assertEqual(self.client.post("/login/", data).status_code, 302)
        other.post("/settings/", {"password": data["password"], "action": "sessions"})
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_revoke_code_and_delete(self):
        code = self.client.post("/register/", self.user).context["code"]
        self.client.post("/settings/", {"action": "rotate", "password": PASSWORD})
        self.assertEqual(Client().post("/recover/", {**self.user, "code": code}).status_code, 400)
        self.client.post("/sites/add/", {"url": URL, "method": "dns"})
        self.client.post("/settings/", {"action": "delete", "password": "wrong"})
        self.assertTrue(Site.objects.exists())
        self.client.post("/settings/", {"action": "delete", "password": PASSWORD})
        self.assertFalse(User.objects.exists())
        self.assertFalse(Site.objects.exists())

    def test_csrf_rate_limit_and_registration_controls(self):
        self.assertEqual(Client(enforce_csrf_checks=True).post("/register/", self.user).status_code, 403)
        with override_settings(REGISTRATION=False):
            self.assertEqual(self.client.post("/register/", self.user).status_code, 403)
        for _ in range(7):
            self.assertEqual(self.client.post("/login/", self.user).status_code, 400)
        self.assertEqual(self.client.post("/login/", self.user).status_code, 429)
        self.assertFalse(User.objects.exists())

    def test_auth_cookie_and_headers(self):
        res = self.client.post("/register/", self.user)
        self.assertEqual(res["Referrer-Policy"], "same-origin")
        self.assertTrue(res.cookies["pulse2_session"]["httponly"])
        self.assertEqual(res.cookies["pulse2_session"]["samesite"], "Strict")
        self.assertIn("no-store", res["Cache-Control"])
        self.assertIn("frame-ancestors 'none'", res["Content-Security-Policy"])
        self.assertEqual(self.client.get("/logout/").status_code, 405)
        self.client.post("/logout/")
        self.assertEqual(self.client.get("/export/").status_code, 302)


@override_settings(PASSWORD_HASHERS=FAST)
class ControlTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password=PASSWORD)
        self.client.force_login(self.user)
        self.site = sites.admit(self.user, URL, "file", "b82f614")
        self.path = f"/sites/{self.site.pk}/"
        self.verify = patch.object(network, "verify", return_value=True).start()
        self.fetch = patch.object(
            network,
            "fetch",
            return_value=network.Sample(200, 41, html="<head></head>", revision="a17c093", verdict="up"),
        ).start()
        self.addCleanup(patch.stopall)

    def post(self, action, **data):
        return self.client.post(self.path + action + "/", data)

    def first(self):
        self.post("verify")
        self.assertEqual(worker.tick(), 1)
        self.site.refresh_from_db()

    def test_proof_methods_expiry_and_replay(self):
        old = self.site.proof_token
        self.post("challenge", method="dns")
        self.site.refresh_from_db()
        self.assertNotEqual(self.site.proof_token, old)
        self.assertContains(self.client.get(self.path), "_pulse.portfolio.example.org")
        self.site.proof_expires = now() - timedelta(seconds=1)
        self.site.save()
        self.post("verify")
        self.verify.assert_not_called()
        self.post("challenge", method="dns")
        self.first()
        self.verify.assert_called_once_with(self.site.host, "dns", self.site.proof_token)
        self.post("verify")
        self.assertEqual(Job.objects.count(), 1)
        self.assertEqual(Observation.objects.get().freshness, "stale")
        self.assertContains(self.client.get(self.path), "Missing page title")

    def test_unverified_wrong_proof_and_throttle(self):
        self.verify.return_value = False
        for act in ("recheck", "resume", "verify", "verify", "publish"):
            self.post(act, name="Portfolio")
        self.verify.assert_called_once_with(self.site.host, "file", self.site.proof_token)
        self.assertFalse(Job.objects.exists())
        self.assertFalse(Site.objects.get().public_key)
        self.assertEqual(worker.tick(), 0)
        self.fetch.assert_not_called()

    def test_proof_change_in_flight(self):
        def change(*args):
            Site.objects.filter(pk=self.site.pk).update(generation=42)
            return True

        self.verify.side_effect = change
        self.post("verify")
        self.assertFalse(Job.objects.exists())

    def test_tenant_boundaries(self):
        self.first()
        second = Client()
        second.force_login(User.objects.create_user("other", password=PASSWORD))
        for suffix in ("", "export/", "preview/"):
            self.assertEqual(second.get(self.path + suffix).status_code, 404)
        for action in (
            "share",
            "publish",
            "revoke",
            "pause",
            "resume",
            "rules",
            "verify",
            "recheck",
            "remove",
            "challenge",
            "import",
            "revision",
        ):
            self.assertEqual(second.post(self.path + action + "/", {"name": "other"}).status_code, 404)
        self.assertEqual(second.get("/export/").json()["sites"], [])
        self.assertEqual(second.get("/operator/").status_code, 404)
        self.assertEqual(Site.objects.get().expected, "b82f614")
        self.assertEqual(Job.objects.count(), 1)
        self.assertEqual(self.client.get("/sites/9999999999999999999999/").status_code, 404)

    def test_public_projection_and_revoke(self):
        self.first()
        private = Incident.objects.create(site=self.site, kind="release")
        event = Incident.objects.create(site=self.site, kind="availability")
        self.assertEqual(self.post("share", incident=private.pk).status_code, 404)
        self.post("share", incident=event.pk)
        self.assertContains(
            self.client.get(self.path + "preview/?name=Portfolio"), "Preview status page"
        )
        self.post("publish", name="https://private.example")
        self.assertFalse(Site.objects.get().public_key)
        self.post("publish", name="Portfolio")
        path = f"/status/{Site.objects.get().public_key}/"
        response = Client().get(path)
        self.assertContains(response, "Availability incident")
        for hidden in (
            self.site.host,
            self.site.proof_token,
            "a17c093",
            "b82f614",
            "/work/",
            "Missing page title",
            "Release incident",
        ):
            self.assertNotContains(response, hidden)
        self.assertIn("no-store", response["Cache-Control"])
        self.post("revoke")
        self.assertEqual(Client().get(path).status_code, 404)
        self.post("publish", name="Portfolio")
        self.assertEqual(Client().get(path).status_code, 404)
        self.assertFalse(Incident.objects.filter(shared=True).exists())

    def test_manual_limit_fix_export_and_remove(self):
        self.first()
        self.post("recheck")
        self.post("recheck")
        self.assertEqual(Job.objects.filter(kind="manual").count(), 1)
        self.assertEqual(Finding.objects.get(rule="title").state, "rechecking")
        self.fetch.return_value = network.Sample(
            200, 38, html="<head><title>Fresh</title></head>", revision="b82f614", verdict="up"
        )
        worker.tick()
        title = Finding.objects.get(rule="title")
        self.assertEqual(title.state, "resolved")
        self.assertIn("Fresh", title.after["evidence"])
        export = self.client.get(self.path + "export/")
        self.assertNotContains(export, self.site.proof_token)
        self.assertEqual(len(export.json()["sites"][0]["observation"]), 2)
        self.post("remove")
        self.assertFalse(Observation.objects.exists())
        self.assertFalse(Finding.objects.exists())

    def test_pause_resume_rollback_rules_and_lab(self):
        self.first()
        self.post("pause")
        self.post("recheck")
        self.assertFalse(Window.objects.filter(end=None).exists())
        self.post("resume")
        self.post("revision", expected="a17c093", rollback="on", grace="60")
        self.assertTrue(Audit.objects.get(kind="release").results["rollback"])
        self.post("rules", exclusions=["title"])
        self.assertEqual(Site.objects.get().exclusions, ["title"])
        self.post("import", report=SimpleUploadedFile("bad.json", b"{}"))
        self.assertFalse(Audit.objects.filter(kind="lab").exists())
        self.assertEqual(self.client.get(self.path).status_code, 200)

    def test_global_manual_cap_and_operator_kill(self):
        self.first()
        Runtime.objects.filter(pk=1).update(manuals=100, day=now().date())
        self.post("recheck")
        self.assertFalse(Job.objects.filter(kind="manual").exists())
        self.user.is_staff = True
        self.user.save()
        self.assertEqual(self.client.get("/operator/").status_code, 200)
        self.client.post("/operator/", {"action": "halt"})
        self.assertEqual(self.client.get("/health/").status_code, 503)
        self.client.post("/operator/", {"action": "resume"})
        self.assertEqual(self.client.get("/health/").json(), {"status": "ok"})


class RaceTests(TransactionTestCase):
    @override_settings(CAPACITY=1)
    def test_last_slot_is_atomic(self):
        barrier = Barrier(2)

        def enroll(user):
            try:
                barrier.wait(timeout=10)
                sites.admit(user, URL, "file", "")
                return True
            except ValueError:
                return False
            finally:
                connections.close_all()

        users = [User.objects.create(username=f"owner{i}") for i in range(2)]
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(enroll, users)), 1)
        self.assertEqual(Site.objects.count(), 1)
