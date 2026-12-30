"""All I/O is intercepted before public DNS or TCP. These also run without Django."""

import json
import socket
import ssl
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

import dns.exception

from monitor import evidence, network
from pulse import probe

HOST = "portfolio.example"
URL = f"https://{HOST}/work/"
TOKEN = "pulse-abc123"
HTML = """<!doctype html><head><title>Winter portfolio</title>
<meta name="pulse-revision" content="a17c093">
<meta name="description" content="Portfolio">
<meta name="viewport" content="width=device-width">
<link rel="canonical" href="/work/"></head><body>
<img width="30" height="40" src="/cover.png"></body>"""


class Destinations(unittest.TestCase):
    def test_normalize_international_hostname_and_default_port(self):
        self.assertEqual(
            network.canonical_url("HTTPS://BÜCHER.Example:443"), "https://xn--bcher-kva.example/"
        )
        self.assertEqual(network.canonical_url(URL + "my%20project"), URL + "my%20project")

    def test_reject_unsafe_or_ambiguous_targets_before_dns(self):
        with patch.object(probe, "_request") as request:
            for target in (
                "https://localhost",
                "https://router.local",
                "https://server.internal",
                "https://0x7f.0x1",
                "https://127.0.0.1",
                "https://[::1]",
                "https://[::ffff:127.0.0.1]",
                "https://169.254.169.254",
                "https://p:secret@portfolio.example",
                "https://portfolio.example:80",
                "http://portfolio.example",
                "https://portfolio.example//x",
                "https://portfolio.example:443@other.example/",
                URL + "?",
                URL + "#fragment",
                URL + "../",
                URL + "%2e./",
                URL + "%2F",
                URL + "%00",
                URL + "%0D",
                URL + "%255c",
                URL + "%zz",
                URL + "%ff",
                URL + "\\",
                URL + "\npath",
                URL + "?secret=hello",
            ):
                with self.subTest(target=target):
                    with self.assertRaises(ValueError):
                        network.canonical_url(target)
                    self.assertEqual(network.fetch(target).verdict, "unknown")
            request.assert_not_called()

    def test_proofs_use_the_exact_host_and_no_redirect(self):
        file = network.proof_location(HOST, "file")
        self.assertEqual(file, "https://portfolio.example/.well-known/pulse-verification.txt")
        with patch.object(
            probe, "_request", return_value=probe.Response(file, 200, {}, TOKEN.encode() + b"\n")
        ) as get:
            self.assertTrue(network.verify(HOST, "file", TOKEN))
            self.assertEqual(get.call_args.args[0], file)
            self.assertFalse(network.verify(HOST, "file", "wrong"))
            self.assertFalse(network.verify(HOST + "/work", "file", TOKEN))
            self.assertFalse(network.verify("127.0.0.1", "file", TOKEN))
            self.assertFalse(network.verify(HOST, "other", TOKEN))
            self.assertEqual(get.call_count, 2)
            for status, body, incomplete in [
                (301, TOKEN, False),
                (200, TOKEN, True),
                (200, " " * 513 + TOKEN, False),
            ]:
                get.return_value = probe.Response(
                    file, status, {"location": URL}, body.encode(), incomplete=incomplete
                )
                self.assertFalse(network.verify(HOST, "file", TOKEN))
            self.assertEqual(get.call_count, 5)

    def test_dns_uses_absolute_txt_name_and_limits_lifetime(self):
        with patch.object(probe, "_pace"), patch.object(network.dns.resolver, "resolve") as query:
            query.return_value = [SimpleNamespace(strings=(b"pulse-", b"abc123"))]
            self.assertTrue(network.verify("www." + HOST, "dns", TOKEN))
            self.assertEqual(query.call_args.args, ("_pulse.www.portfolio.example.", "TXT"))
            self.assertFalse(query.call_args.kwargs["search"])
            self.assertLessEqual(query.call_args.kwargs["lifetime"], 8)
            self.assertFalse(network.verify(HOST, "dns", "wrong"))
            query.side_effect = dns.exception.Timeout
            self.assertFalse(network.verify(HOST, "dns", TOKEN))

    def test_mixed_dns_answers_block_proof_and_observation_before_connect(self):
        answers = [(0, 0, 0, "", (ip, 443)) for ip in ("8.8.8.8", "fd00::42")]
        with (
            patch.object(probe, "_pace"),
            patch.object(socket, "getaddrinfo", return_value=answers),
            patch.object(socket, "socket") as make,
        ):
            self.assertFalse(network.verify(HOST, "file", TOKEN))
            self.assertEqual(network.fetch(URL).verdict, "unknown")
            make.assert_not_called()

    def test_refuse_to_follow_http_redirects_even_inside_origin(self):
        for destination in (
            "/other",
            "http://portfolio.example",
            "https://evil.example/",
            "//127.0.0.1",
        ):
            with patch.object(
                probe, "_request", return_value=probe.Response(URL, 302, {"location": destination})
            ) as get:
                sample = network.fetch(URL)
                self.assertEqual(sample.verdict, "unknown")
                self.assertIsNone(sample.html)
                self.assertEqual(get.call_count, 1)

    def test_bounded_wire_sample_and_revision_without_any_subrequests(self):
        client, server = socket.socketpair()
        body = HTML.encode()
        with (
            client,
            server,
            patch.object(probe, "_pace"),
            patch.object(probe, "_connect", return_value=client) as connect,
        ):
            server.sendall(
                f"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: {len(body)}\r\nX-Robots-Tag: noindex\r\n\r\n".encode()
                + body
            )
            sample = network.fetch(URL)
            self.assertEqual(
                (sample.verdict, sample.revision, sample.size), ("up", "a17c093", len(body))
            )
            self.assertTrue(sample.noindex)
            self.assertNotIn("Winter portfolio", repr(sample))
            request = server.recv(2048)
            self.assertIn(b"GET /work/ HTTP/1.1", request)
            self.assertNotIn(b"Authorization", request)
            self.assertNotIn(b"Cookie", request)
            connect.assert_called_once()

    def test_bad_tls_timeouts_and_dns_failure(self):
        for error, verdict in [
            (ssl.SSLCertVerificationError, "down"),
            (TimeoutError, "down"),
            (socket.gaierror, "unknown"),
        ]:
            with patch.object(probe, "_request", side_effect=error("private information")):
                result = network.fetch(URL)
                self.assertEqual(result.verdict, verdict)
                self.assertNotIn("private", repr(result))
                self.assertFalse(network.verify(HOST, "file", TOKEN))

    def test_status_classification_and_incomplete_content(self):
        for code, verdict in [
            (204, "up"),
            (401, "denied"),
            (403, "denied"),
            (429, "limited"),
            (404, "down"),
            (503, "down"),
        ]:
            with patch.object(probe, "_request", return_value=probe.Response(URL, code, {})):
                result = network.fetch(URL)
                self.assertEqual(result.verdict, verdict)
                self.assertIsNone(result.html)
        with patch.object(
            probe,
            "_request",
            return_value=probe.Response(URL, 200, {"content-encoding": "gzip"}, incomplete=True),
        ):
            sample = network.fetch(URL)
            self.assertEqual((sample.verdict, sample.compression), ("up", "gzip"))
            self.assertIsNone(sample.size)
            self.assertIsNone(sample.html)


class Rules(unittest.TestCase):
    sample = network.Sample(200, 135, html=HTML, size=len(HTML), verdict="up")

    def check(self, sample):
        return evidence.evaluate(sample, [100, 110, 120, 100, 110], [])

    def test_all_rules_pass_on_controlled_html(self):
        report = self.check(self.sample)
        self.assertEqual(set(report), set(evidence.RULES))
        self.assertEqual(len(report), 8)
        for result in report.values():
            self.assertIs(result["failed"], False)
            self.assertTrue(
                all(
                    result[k]
                    for k in ("title", "priority", "confidence", "impact", "fix", "retest", "evidence")
                )
            )

    def test_metadata_regression_and_fix(self):
        bad = replace(
            self.sample,
            html="<head><template><title>Ignore</title></template><title> </title></head><svg><title>Icon</title></svg>",
        )
        before = self.check(bad)
        self.assertTrue(before["title"]["failed"])
        self.assertTrue(before["description"]["failed"])
        self.assertTrue(before["viewport"]["failed"])
        self.assertIn("<title>", before["title"]["fix"])
        after = self.check(self.sample)
        self.assertFalse(after["title"]["failed"])
        self.assertIn("Winter portfolio", after["title"]["evidence"])
        self.assertEqual(self.check(bad)["title"], before["title"])
        for failed in (
            network.Sample(error="timeout", verdict="down"),
            network.Sample(status=200, verdict="up"),
        ):
            self.assertTrue(all(v["failed"] is None for v in self.check(failed).values()))

    def test_conflicting_canonical_and_indexing_and_missing_dimensions(self):
        source = HTML.replace(
            "</head>",
            '<link rel="alternate canonical" href="https://x.example/private"><meta name="robots" content="none"></head>',
        )
        report = self.check(
            replace(self.sample, html=source + '<img src="hidden" width="0" height="50">')
        )
        for key in ("noindex", "canonical", "dimensions"):
            self.assertTrue(report[key]["failed"])
        self.assertNotIn("private", repr(report))
        self.assertTrue(self.check(replace(self.sample, noindex=True))["noindex"]["failed"])
        self.assertNotIn("noindex", evidence.evaluate(self.sample, [], ["noindex"]))

    def test_size_limit_and_timing_noise(self):
        self.assertFalse(self.check(replace(self.sample, size=262144))["size"]["failed"])
        self.assertTrue(self.check(replace(self.sample, size=262145))["size"]["failed"])
        for prior, current, outcome in [
            ([100] * 4, 999, None),
            ([100] * 3 + [300, 300], 300, False),
            ([100] * 3 + [301, 301], 301, True),
            ([100] * 3 + [200, 900], 900, None),
            ([1000] * 3 + [1500, 1500], 1500, False),
            ([1000] * 3 + [1501, 1501], 1501, True),
        ]:
            self.assertIs(
                evidence.evaluate(replace(self.sample, ms=current), prior, [])["slowdown"]["failed"],
                outcome,
            )

    def test_title_sensitive_text_is_not_quoted(self):
        for value in (
            "ghp_secret",
            "hidden@example.org",
            "&lt;img onerror=evil()&gt;",
            "https://x.example/?any",
            "x" * 128,
        ):
            report = self.check(replace(self.sample, html=f"<title>{value}</title>"))
            self.assertIn("withheld", report["title"]["evidence"])
            self.assertNotIn(value, repr(report))


class Lab(unittest.TestCase):
    report = {
        "lighthouseVersion": "12.3.4",
        "fetchTime": "2025-06-04T01:02:03Z",
        "requestedUrl": URL,
        "finalDisplayedUrl": URL,
        "userAgent": "Chrome/123.0.12.0 private data",
        "configSettings": {"formFactor": "mobile", "throttlingMethod": "simulate"},
        "categories": {"performance": {"score": 0.87}},
        "audits": {
            "largest-contentful-paint": {"numericValue": 1245.68},
            "cumulative-layout-shift": {"numericValue": 0.118},
        },
        "screenshot": "<script>private data</script>",
    }

    def test_projection_discards_raw_input_marks_missing_metrics(self):
        result = evidence.validate_lab(self.report, URL)
        self.assertIn("User supplied", result["source"])
        self.assertEqual((result["performance"], result["lcp_ms"], result["cls"]), (87, 1245.68, 0.118))
        self.assertIsNone(result["tbt_ms"])
        self.assertNotIn("inp", result)
        self.assertNotIn("private", repr(result))
        self.assertNotIn("script", repr(result))

    def test_reject_mismatched_or_malformed_lab_data(self):
        for bad in (
            {"requestedUrl": "https://other.example"},
            {"mainDocumentUrl": URL + "?token=private"},
            {"finalDisplayedUrl": URL + "other"},
            {"configSettings": {"formFactor": "<script>"}},
            {"fetchTime": "2025-01-01"},
            {"fetchTime": "9999-01-01T00:00:00Z"},
            {"lighthouseVersion": "malicious"},
            {"audits": []},
            {"categories": {"performance": {"score": 2}}},
            {"runtimeError": {"code": "FAILED"}},
            *(
                {"audits": {"total-blocking-time": {"numericValue": value}}}
                for value in (float("nan"), float("inf"), -1, True, "500", {})
            ),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evidence.validate_lab({**self.report, **bad}, URL)

    def test_reduced_report_import_roundtrip_and_strict_json_limits(self):
        result = evidence.parse_lab(json.dumps(self.report).encode(), URL)
        raw = json.dumps(evidence._minimal_lab(result, URL)).encode()
        self.assertNotIn(b"private", raw)
        self.assertEqual(evidence.parse_lab(raw, URL), result)
        for invalid in (b"[" * 5000, b"\xff", b" " * 2097153, b'{"x":null,"x":3}', b'{"x":NaN}'):
            with self.assertRaises(ValueError):
                evidence.parse_lab(invalid, URL)
