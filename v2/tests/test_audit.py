import ssl
import time
import unittest
from unittest.mock import patch

from pulse import audit, probe

ORIGIN = "https://portfolio.example"
PAGE = ORIGIN + "/project/"
HOSTS = ["portfolio.example"]
ROBOTS = ORIGIN + "/robots.txt"


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.responses = {
            ROBOTS: probe.Response(ROBOTS, 404, {}, expires=int(time.time()) + 90 * 86_400),
            PAGE: probe.Response(PAGE, 200, {}, b"<title>Example</title>"),
        }
        mock_fetch = patch.object(probe, "fetch", side_effect=self.respond)
        self.fetch = mock_fetch.start()
        self.addCleanup(mock_fetch.stop)
        mock_sleep = patch.object(audit.time, "sleep")
        self.sleep = mock_sleep.start()
        self.addCleanup(mock_sleep.stop)

    def respond(self, url, hosts, deadline, *, redirects):
        self.assertEqual(hosts, HOSTS)
        self.assertEqual(redirects, 0)
        self.assertGreater(deadline, time.monotonic())
        return self.responses.get(url, probe.Response(url, 404, {}))

    def test_seo_sample_and_budget(self):
        self.responses[ROBOTS] = probe.Response(
            ROBOTS,
            200,
            {},
            b"User-agent: *\nDisallow: /hidden\nCrawl-delay: 2\nSitemap: https://portfolio.example/map.xml",
            expires=int(time.time()) + 5 * 86_400,
        )
        self.responses[PAGE] = probe.Response(
            PAGE,
            200,
            {"x-robots-tag": "nofollow"},
            b"""<title>Hello &amp; world</title>
                <link rel="canonical" href="/project/"><meta name="robots" content="noindex">
                <a href="//other.example/a">Other</a><a href="?token=private">Private</a>
                <a href="/hidden">Blocked</a><a href="#f">Fragment</a>
                <a href="a">A</a><a href="a#fragment">Same A</a><a href="b">B</a>
                <a href="c">C</a><a href="d">D</a>""",
        )
        self.responses[ORIGIN + "/map.xml"] = probe.Response(
            ORIGIN + "/map.xml", 200, {}, b"<urlset></urlset>"
        )
        self.responses[PAGE + "a"] = probe.Response(PAGE + "a", 200, {})
        result = audit.run(PAGE, HOSTS)
        self.assertEqual(result["Title"], "Hello & world")
        self.assertEqual(result["Canonical"], "Matches page URL")
        self.assertEqual(result["Indexing"], "nofollow, noindex")
        self.assertIn("Warning", result["TLS"])
        self.assertIn("sitemap detected", result["Sitemap"])
        self.assertIn("Link 5 · HTTP 200", result["Same-site links"])
        self.assertIn("HTTP 404", result["Same-site links"])
        self.assertNotIn("private", repr(result))
        self.assertEqual(
            [c.args[0] for c in self.fetch.call_args_list],
            [ROBOTS, PAGE, ORIGIN + "/map.xml", PAGE + "a", PAGE + "b", PAGE + "c"],
        )
        self.assertEqual(self.sleep.call_count, 5)
        self.sleep.assert_called_with(2.0)

    def test_skip_cross_origin_links_and_sitemap(self):
        self.responses[ROBOTS] = probe.Response(ROBOTS, 200, {}, b"Sitemap: https://other.example/map")
        self.responses[PAGE] = probe.Response(
            PAGE,
            200,
            {},
            b"""
            <base href="https://other.example/"><a href="docs">Offsite</a>
            <a href="http://portfolio.example/link">Protocol</a>
            <a href="http://127.0.0.1/">Local</a>
            <link rel="canonical" href="/project/">""",
        )
        result = audit.run(PAGE, HOSTS)
        self.assertEqual(result["Canonical"], "Differs from page URL")
        self.assertEqual(result["Same-site links"], "No eligible links")
        self.assertEqual(self.fetch.call_count, 2)

    def test_no_authorization_or_failed_policy_stops_audit(self):
        audit.run(PAGE, [])
        self.fetch.assert_not_called()
        for code, body in [
            (503, b""),
            (403, b""),
            (200, b"User-agent: *\nDisallow: /"),
            (200, b"User-agent: *\nDisallow: /proj*"),
        ]:
            self.responses[ROBOTS] = probe.Response(ROBOTS, code, {}, body)
            self.fetch.reset_mock()
            self.assertIn("Audit", audit.run(PAGE, HOSTS))
            self.assertEqual(self.fetch.call_count, 1)

    def test_deadline_and_throttle(self):
        self.responses[ROBOTS] = probe.Response(ROBOTS, 200, {}, b"User-agent: *\nCrawl-delay: 60")
        self.assertIn("Time budget", audit.run(PAGE, HOSTS)["Audit"])
        self.assertEqual(self.fetch.call_count, 1)
        self.responses[ROBOTS] = probe.Response(ROBOTS, 404, {})
        self.responses[PAGE] = probe.Response(PAGE, 429, {})
        self.assertIn("Stopped", audit.run(PAGE, HOSTS)["Audit"])
        self.assertEqual(self.fetch.call_count, 3)

    def test_tls_failure_and_missing_metadata(self):
        self.responses[PAGE] = probe.Response(PAGE, 200, {}, b"<p>Text</p>")
        result = audit.run(PAGE, HOSTS)
        self.assertEqual(result["Title"], "Missing")
        self.assertEqual(result["Canonical"], "Missing")
        self.assertEqual(result["Sitemap"], "HTTP 404")
        self.fetch.side_effect = ssl.SSLCertVerificationError("private")
        self.assertEqual(audit.run(PAGE, HOSTS), {"TLS": "Certificate verification failed"})

    def test_changes_exclude_missing_results_and_old_summary(self):
        prior = {"Title": "A", "TLS": "OK", "Changes": "ignore"}
        self.assertIn("First audit", audit.compare(None, prior))
        self.assertIn("No comparable", audit.compare(prior, {"Audit": "Unavailable"}))
        self.assertIn("No changes", audit.compare(prior, {"Title": "A"}))
        summary = audit.compare(prior, {"Title": "B", "Changes": "ignore", "New": "field"})
        self.assertIn("Title", summary)
        self.assertNotIn("TLS", summary)
