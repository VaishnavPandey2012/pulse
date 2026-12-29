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

    def pages(self, *, link=True, attempt=1):
        current = status(1, "success")
        if link:
            current["log_url"] = "https://github.com/owner/repo/actions/runs/42/job/8"
        run = dict(
            id=42,
            repository={"full_name": REPO},
            head_sha=deploy(1)["sha"],
            path=".github/workflows/deploy.yml",
            run_number=7,
            run_attempt=attempt,
            conclusion="success",
            status="completed",
            created_at="2026-12-01T17:58:00Z",
            updated_at="2026-12-01T18:01:00Z",
        )
        build = dict(
            id=7,
            run_id=42,
            head_sha=run["head_sha"],
            name="build",
            conclusion="success",
            completed_at="2026-12-01T17:59:50Z",
        )
        job = dict(
            build,
            id=8,
            name="deploy",
            started_at="2026-12-01T18:00:00Z",
            completed_at="2026-12-01T18:00:04Z",
        )
        return [
            [deploy(1)],
            [current],
            dict(total_count=1, workflow_runs=[run]),
            dict(total_count=2, jobs=[build, job]),
        ]

    def resolve(self, *payloads):
        self.respond(*payloads)
        return github.latest(REPO, ENV, pages_workflow="deploy.yml")

    def test_pages_source_uses_independent_build_run(self):
        for link in (False, True):
            args = self.pages(link=link, attempt=2)
            runs = args[2]["workflow_runs"]
            runs.append(dict(runs[0], id=41, run_number=6, updated_at="2026-12-01T17:59:00Z"))
            args[2]["total_count"] = 2
            data = self.resolve(*args)
            self.assertEqual(data["revision"], "pages-7-2")
            self.assertIn("/actions/runs/42/attempts/2/jobs?", self.get.call_args.args[0])

    def test_pages_deploy_only_retry_uses_earlier_build(self):
        args = self.pages(attempt=2)
        build = args[3]["jobs"].pop(0)
        args[3]["total_count"] = 1
        result = self.resolve(*args, dict(total_count=1, jobs=[build]))
        self.assertEqual(result["revision"], "pages-7-1")

    def test_pages_requires_consistent_metadata(self):
        for field, bad in (
            ("head_sha", "a" * 40),
            ("id", 43),
            ("run_attempt", 0),
            ("run_number", True),
            ("path", ".github/workflows/other.yml"),
            ("conclusion", "failure"),
        ):
            args = self.pages()
            args[2]["workflow_runs"][0][field] = bad
            self.assertIsNone(self.resolve(*args)["revision"])
        for change in (
            dict(id=9),
            dict(name="preview"),
            dict(conclusion="cancelled"),
            dict(head_sha="a" * 40),
            dict(started_at="2026-12-03T00:00:00Z"),
        ):
            args = self.pages()
            args[3]["jobs"][1].update(change)
            self.assertIsNone(self.resolve(*args)["revision"])

    def test_pages_does_not_guess_on_ambiguity_or_missing_jobs(self):
        args = self.pages(link=False)
        runs = args[2]["workflow_runs"]
        runs.append(dict(runs[0], id=41))
        args[2]["total_count"] = 2
        self.assertIsNone(self.resolve(*args)["revision"])
        args = self.pages()
        args[3]["total_count"] = 3
        self.assertIsNone(self.resolve(*args)["revision"])
        args = self.pages()
        args[3]["jobs"][0]["conclusion"] = "skipped"
        self.assertIsNone(self.resolve(*args)["revision"])

    def test_pages_limits_workflow_names_and_ignores_untrusted_links(self):
        for name in ("../run.yml", "deploy.yml?x", "/file.yml", "https://example.org/ci.yml"):
            self.assertIsNone(github.latest(REPO, ENV, pages_workflow=name)["revision"])
        self.get.assert_not_called()
        args = self.pages()
        args[1][0]["log_url"] = "https://example.org/"
        self.assertIsNone(self.resolve(*args)["revision"])
        self.assertEqual(self.get.call_count, 2)
