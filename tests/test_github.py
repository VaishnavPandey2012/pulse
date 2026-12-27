import json
import unittest
from unittest.mock import patch

from pulse import github, probe

REPO = "owner/repo"
ENV = "github-pages"
ROOT = "https://api.github.com/repos/owner/repo/deployments"


def deploy(number, environment=ENV):
    return {
        "id": number,
        "environment": environment,
        "url": f"{ROOT}/{number}",
        "sha": f"{number:040x}",
        "created_at": f"2026-12-{number:02}T18:00:00Z",
    }


def status(number, state):
    return {
        "id": number,
        "created_at": f"2026-12-{number:02}T18:00:03Z",
        "state": state,
    }


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        reset = patch.object(github, "_RESUME", 0.0)
        reset.start()
        self.addCleanup(reset.stop)
        transport = patch.object(probe, "_request")
        self.get = transport.start()
        self.addCleanup(transport.stop)

    def respond(self, *payloads):
        self.get.side_effect = [
            probe.Response(ROOT, 200, {}, json.dumps(data).encode()) for data in payloads
        ]

    def test_environment_repo_status_order_and_api_origin(self):
        self.respond(
            [deploy(1), deploy(4, "preview"), deploy(2), deploy(2)],
            [status(1, "failure"), status(2, "success"), status(1, "queued")],
        )
        data = github.latest(REPO, ENV, "private")
        self.assertEqual(data["state"], "success")
        self.assertEqual(data["revision"], deploy(2)["sha"])
        self.assertEqual(data["deployed_at"], "2026-12-02T18:00:03Z")
        self.assertEqual(data["id"], 2)
        self.assertNotIn("private", repr(data))
        self.assertEqual(self.get.call_count, 2)
        self.assertIn("environment=github-pages", self.get.call_args_list[0].args[0])
        self.assertEqual(self.get.call_args.args[0], f"{ROOT}/2/statuses?per_page=20")
        self.assertEqual(self.get.call_args.kwargs["extra"]["Authorization"], "Bearer private")

    def test_pending_or_failed_attempt_keeps_previous_success(self):
        for latest, state in (("failure", "failed"), ("in_progress", "pending"), ("queued", "pending")):
            self.respond([deploy(1), deploy(3), deploy(3)], [status(3, latest)], [status(1, "success")])
            data = github.latest(REPO, ENV)
            self.assertEqual(data["state"], state)
            self.assertEqual(data["id"], 1)
            self.assertEqual(data["revision"], deploy(1)["sha"])
            self.assertNotIn("Authorization", self.get.call_args.kwargs["extra"])

    def test_no_unjustified_success(self):
        self.respond([deploy(1)], [])
        self.assertEqual(github.latest(REPO, ENV)["state"], "pending")
        self.respond([deploy(1)], [status(1, "success"), status(2, "inactive")])
        self.assertIsNone(github.latest(REPO, ENV)["revision"])
        self.respond([deploy(1, "preview")])
        self.assertEqual(github.latest(REPO, ENV)["state"], "unknown")
        self.respond([deploy(1)], [{**status(1, "success"), "environment": "preview"}])
        self.assertIsNone(github.latest(REPO, ENV)["revision"])
        self.respond([{**deploy(1), "sha": "not a commit"}], [status(1, "success")])
        self.assertIsNone(github.latest(REPO, ENV)["revision"])

    def test_cannot_follow_an_untrusted_url_or_redirect(self):
        self.respond([{**deploy(1), "url": "https://evil.example/1"}])
        self.assertEqual(github.latest(REPO, ENV, "private")["state"], "unknown")
        self.assertEqual(self.get.call_count, 1)
        self.get.side_effect = [probe.Response(ROOT, 301, {"location": "https://evil.example/"})]
        self.assertEqual(github.latest(REPO, ENV, "private")["state"], "unknown")
        self.assertEqual(self.get.call_count, 2)

    def test_query_encoding_and_invalid_config(self):
        for repo in ("private", "../owner/repo", "owner/..", "owner/repo?x", "a/b/c"):
            self.assertEqual(github.latest(repo, ENV)["state"], "unknown")
        self.assertEqual(github.latest(REPO, "")["state"], "unknown")
        self.assertEqual(github.latest(REPO, ENV, "private\r\nsecret")["state"], "unknown")
        self.get.assert_not_called()
        self.respond([])
        github.latest(REPO, "prod&env=qa")
        self.assertIn("environment=prod%26env%3Dqa", self.get.call_args.args[0])

    def test_denied_data_or_upstream_outage_is_unknown(self):
        for code in (401, 403, 404, 500, 503, 200):
            self.get.return_value = probe.Response(ROOT, code, {}, b"private data")
            data = github.latest(REPO, ENV)
            self.assertEqual(data["state"], "unknown")
            self.assertIsNone(data["revision"])
            self.assertNotIn("private", repr(data))
        self.get.side_effect = TimeoutError("private network error")
        data = github.latest(REPO, ENV)
        self.assertEqual(data["state"], "unknown")
        self.assertNotIn("private", repr(data))

    def test_rate_limited_calls_stop(self):
        for code, fields in ((403, {"x-ratelimit-remaining": "0"}), (429, {"retry-after": "90"})):
            with patch.object(github, "_RESUME", 0.0):
                self.get.reset_mock()
                self.get.return_value = probe.Response(ROOT, code, fields)
                for _ in range(2):
                    result = github.latest(REPO, ENV)
                    self.assertEqual(result["state"], "unknown")
                    self.assertIn("rate limit", result["detail"])
                self.assertEqual(self.get.call_count, 1)

    def test_bounded_history(self):
        self.respond([deploy(n) for n in range(1, 10)], *([[]] * 5))
        result = github.latest(REPO, ENV)
        self.assertEqual(result["state"], "pending")
        self.assertIsNone(result["revision"])
        self.assertEqual(self.get.call_count, 6)
