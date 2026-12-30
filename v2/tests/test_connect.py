import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pulse import github, probe
from pulse.service import Service
from pulse.store import Store
from pulse.views import snapshot


class ConnectTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "hosts.txt"
        self.store = Store(self.path.with_suffix(".db"))
        self.addCleanup(self.store.close)
        self.app = Service(self.store, [], desktop_hosts=self.path)
        self.fields = dict(name="Site", url="https://example.org/", mode="health")

    def test_exact_consent_only(self):
        for service, host in ((Service(self.store, []), "example.org"), (self.app, "example.com")):
            with self.assertRaises(ValueError):
                service.connect(self.fields, host)
        with self.assertRaises(ValueError):
            self.app.connect(self.fields | {"url": "https://example.org/?secret"}, "example.org")
        self.assertFalse(self.path.exists())
        self.assertEqual(self.app.hosts, [])
        self.app.connect(self.fields, "example.org")
        self.assertEqual(self.path.read_text(), "example.org")
        self.assertEqual(self.app.hosts, ["example.org"])

    def test_discover_without_following_remote_url(self):
        repo = "sample/site"
        at = "2026-01-12T00:00:00Z"
        deploy = dict(
            id=1,
            created_at=at,
            environment="github-pages",
            sha="a" * 40,
            url="https://api.github.com/repos/sample/site/deployments/1",
        )
        for url in (
            "https://example.org/",
            "https://127.0.0.1/",
            "https://example.org/?secret",
            "file:///tmp",
        ):
            status = dict(id=2, created_at=at, state="success", environment_url=url)
            with patch("pulse.github._get", side_effect=[[deploy], [status]]) as get:
                out = github.discover(repo, "github-pages")
                self.assertEqual(out["url"], url if url == self.fields["url"] else "")
                self.assertEqual(out["revision"], "a" * 40)
                self.assertEqual(get.call_count, 2)
        with self.assertRaises(ValueError):
            github.discover("sample/../site", "github-pages")

    def test_daily_beyond_history_and_public_boundary(self):
        mid = self.app.create({}, simulation=True)
        with self.store.transaction():
            m = self.store.get(mid)
            for day, count in ((1, 2), (2, 65)):
                for _ in range(count):
                    result = probe.check(probe.DEMO_URL, "b82f614", fixture="match")
                    self.app._record(m, result, f"2026-01-0{day}T10:00:00.000Z")
        data = snapshot(self.app)["monitors"][0]
        self.assertEqual(len(data["checks"]), 60)
        self.assertEqual([row["checks"] for row in data["daily"]], [65, 2])
        self.assertEqual(data["daily"][0]["verified"], 65)
        self.assertEqual(snapshot(self.app, public=True), {"sites": []})
