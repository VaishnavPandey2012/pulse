"""All network boundaries are isolated. Never make live site requests in this suite."""

import socket
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from pulse import probe

URL = "https://portfolio.example/docs/"
HOSTS = ["portfolio.example"]
REV = "b82f614"


class FixtureTests(unittest.TestCase):
    def test_controlled_conditions(self):
        cases = [
            ("match", 200, "verified", "up", REV),
            ("stale", 200, "mismatch", "up", "a17c093"),
            ("missing", 200, "unverified", "up", None),
            ("malformed", 200, "unverified", "up", None),
            ("outage", 503, "unreachable", "down", None),
            ("timeout", None, "unreachable", "down", None),
        ]
        with patch.object(probe, "_request") as external:
            for name, status, verdict, reachability, observed in cases:
                with self.subTest(name=name):
                    result = probe.check(probe.DEMO_URL, REV, fixture=name)
                    self.assertEqual(result["status"], status)
                    self.assertEqual(result["verdict"], verdict)
                    self.assertEqual(result["reachability"], reachability)
                    self.assertEqual(result["observed"], observed)
                    self.assertGreaterEqual(result["latency_ms"], 0)
                    self.assertEqual(result["final_url"], probe.DEMO_URL)
                    self.assertTrue(result["action"])
            external.assert_not_called()

    def test_simulation_never_authorizes_another_target(self):
        with self.assertRaises(ValueError):
            probe.check(URL, REV, fixture="match")
        with self.assertRaises(ValueError):
            probe.check(probe.DEMO_URL, REV, hosts=["demo.invalid"])


class EvidenceTests(unittest.TestCase):
    def checked(self, body, mode="marker", expected=REV):
        response = probe.Response(URL, 200, {}, body.encode())
        with patch.object(probe, "_request", return_value=response):
            return probe.check(URL, expected, hosts=HOSTS, mode=mode)

    def test_marker_order_and_rollback(self):
        html = "<MeTa CoNTEnt='a17c093' name='pulse-revision'>"
        self.assertEqual(self.checked(html, expected="a17c093")["verdict"], "verified")
        self.assertEqual(self.checked(html)["verdict"], "mismatch")
        self.assertEqual(self.checked(html, expected="")["verdict"], "unverified")

    def test_marker_after_head_or_in_foreign_content_is_not_proof(self):
        marker = f'<meta name="pulse-revision" content="{REV}">'
        for page in (f"<body>{marker}", f"<head></head>{marker}", f"<svg>{marker}</svg>"):
            self.assertEqual(self.checked(page)["verdict"], "unverified")

    def test_markers_must_be_unique_and_active(self):
        tag = f'<meta name="pulse-revision" content="{REV}">'
        for html in (
            f"<!-- {tag} -->",
            f"<script>{tag}</script>",
            f"<textarea>{tag}</textarea>",
            f"<template>{tag}</template>",
            tag + tag,
            '<meta name="pulse-revision" content="a" content="b">',
            '<meta name="pulse-revision" content="secret?key=value">',
            '<meta name="pulse-revision" content="ghp_dummy_secret">',
        ):
            result = self.checked(html)
            self.assertEqual(result["verdict"], "unverified")
            self.assertIsNone(result["observed"])
            self.assertNotIn("secret", repr(result))

    def test_plain_text_markup_is_not_page_evidence(self):
        html = f'<meta name="pulse-revision" content="{REV}">'.encode()
        response = probe.Response(URL, 200, {"content-type": "text/plain"}, html)
        with patch.object(probe, "_request", return_value=response):
            result = probe.check(URL, REV, hosts=HOSTS)
            self.assertEqual(result["reachability"], "up")
            self.assertEqual(result["verdict"], "unverified")

    def test_rate_budget_prevents_an_extra_request(self):
        with patch.dict(probe._NEXT, {"portfolio.example": time.monotonic() + 10}):
            with self.assertRaises(probe.Blocked):
                probe._pace("portfolio.example", time.monotonic() + 1)

    def test_assertions_disclose_weaker_evidence(self):
        text = self.checked("<h1>Ready</h1>", "text", "Ready")
        self.assertEqual(text["verdict"], "verified")
        self.assertIsNone(text["observed"])
        self.assertIn("unknown", text["evidence"])
        self.assertEqual(self.checked("Ready", "text", "ready")["verdict"], "mismatch")
        version = self.checked(REV + "\n", "file")
        self.assertIn("file only", version["evidence"])
        self.assertEqual(version["observed"], REV)
        self.assertEqual(self.checked("{}", "file")["verdict"], "unverified")
        self.assertIsNone(self.checked("OK", "health")["observed"])

    def test_http_failure_and_bounded_retries(self):
        for status, count in ((404, 1), (429, 1), (503, 3)):
            with patch.object(probe, "_request", return_value=probe.Response(URL, status, {})) as get:
                result = probe.check(URL, REV, hosts=HOSTS, retries=2)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["verdict"], "unreachable")
                self.assertEqual(get.call_count, count)
        with patch.object(probe, "_request", side_effect=TimeoutError("private")) as get:
            result = probe.check(URL, REV, hosts=HOSTS, retries=1)
            self.assertEqual(get.call_count, 2)
            self.assertEqual(result["status"], None)
            self.assertNotIn("private", repr(result))

    def test_late_success(self):
        replies = [
            probe.Response(URL, 502, {}),
            probe.Response(URL, 200, {}, REV.encode()),
        ]
        with patch.object(probe, "_request", side_effect=replies):
            result = probe.check(URL, REV, hosts=HOSTS, mode="file")
        self.assertEqual(result["verdict"], "verified")


class TransportTests(unittest.TestCase):
    def test_exact_approval_and_safe_url(self):
        self.assertEqual(probe.validate_url("https://PORTFOLIO.example:443/docs/", HOSTS), URL)
        for url in [
            "file:///etc/passwd",
            "http://127.0.0.1",
            "https://[::1]",
            "http://0177.0.0.1",
            "http://0x7f.0x1",
            "http://metadata.internal",
            "http://device.local",
            "https://xn--a.example:8443",
            "http://localhost",
            "https://x:secret@portfolio.example",
            "https://portfolio.example@evil.example",
            "https://sub.portfolio.example",
            URL + "#fragment",
            URL + "?token=value",
            URL + " \tline",
            URL + "\\backslash",
            "https://portfolio.example//evil",
        ]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                probe.validate_url(
                    url,
                    [
                        *HOSTS,
                        "device.local",
                        "127.0.0.1",
                        "0x7f.0x1",
                        "xn--a.example",
                        "metadata.internal",
                    ],
                )
        with self.assertRaises(ValueError):
            probe.check(URL, REV)

    def test_unsafe_dns_fails_before_connecting(self):
        for ip in (
            "127.0.0.1",
            "10.1.2.3",
            "100.64.0.1",
            "169.254.169.254",
            "168.63.129.16",
            "192.168.1.5",
            "0.0.0.0",
            "224.0.0.251",
            "192.0.2.3",
            "240.0.0.1",
            "::1",
            "::ffff:127.0.0.1",
            "fe80::1",
            "fc00::1",
            "ff02::1",
            "64:ff9b::a00:1",
            "2002:a00:1::",
            "2001:db8::1",
        ):
            self.assertFalse(probe._public(ip), ip)
        addresses = [(0, 0, 0, "", ("8.8.8.8", 443)), (0, 0, 0, "", ("10.1.2.3", 443))]
        with (
            patch.object(socket, "getaddrinfo", return_value=addresses),
            patch.object(socket, "socket") as create,
        ):
            with self.assertRaises(probe.Blocked):
                probe._connect("portfolio.example", True, time.monotonic() + 2)
            create.assert_not_called()

    def test_dns_uses_the_same_time_budget(self):
        gate = threading.Event()

        def slow(*_args, **_kwargs):
            gate.wait(1)
            return []

        try:
            with (
                patch.object(socket, "getaddrinfo", side_effect=slow),
                self.assertRaises(TimeoutError),
            ):
                probe._resolve("portfolio.example", 443, time.monotonic() + 0.03)
        finally:
            gate.set()

    def test_pin_ip_keep_tls_identity_and_reject_bad_peer(self):
        fake = MagicMock()
        fake.getpeername.return_value = ("8.8.8.8", 443)
        with (
            patch.object(socket, "socket", return_value=fake),
            patch.object(probe, "_resolve", return_value=["8.8.8.8"]),
            patch.object(probe, "_tls") as tls,
        ):
            probe._connect("portfolio.example", True, time.monotonic() + 1)
            fake.connect.assert_called_once_with(("8.8.8.8", 443))
            tls.return_value.wrap_socket.assert_called_once_with(
                fake, server_hostname="portfolio.example"
            )
            fake.getpeername.return_value = ("127.0.0.1", 443)
            with self.assertRaises(probe.Blocked):
                probe._connect("portfolio.example", True, time.monotonic() + 1)

    def test_redirects_and_limit(self):
        for location in (
            "http://portfolio.example/",
            "https://other.example/",
            "//localhost/",
            "https://127.0.0.1/",
            "/other?token=secret",
            "/to\r\nunsafe",
        ):
            redirect = probe.Response(URL, 302, {"location": location})
            with patch.object(probe, "_request", return_value=redirect) as get:
                result = probe.check(URL, REV, hosts=HOSTS)
                self.assertEqual(result["reachability"], "unknown")
                self.assertNotIn("secret", repr(result))
                self.assertEqual(get.call_count, 1)
        redirect = probe.Response(URL, 301, {"location": "/other/"})
        with patch.object(probe, "_request", return_value=redirect) as get:
            self.assertEqual(probe.check(URL, REV, hosts=HOSTS)["verdict"], "unverified")
            self.assertEqual(get.call_count, 4)
        final = "https://portfolio.example/other/"
        with patch.object(
            probe, "_request", side_effect=[redirect, probe.Response(final, 204, {})]
        ) as get:
            self.assertEqual(probe.check(URL, "", hosts=HOSTS, mode="health")["final_url"], final)
            self.assertEqual(get.call_args.args[0], final)

    def test_wire_response_limits(self):
        for header, body in [
            ("Content-Length: 9999999", b"<meta>"),
            ("Content-Length: -1", b"invalid"),
            ("Content-Length: 100", b"short"),
            ("Content-Encoding: gzip", b"data"),
            ("Content-Length: 2\r\nContent-Length: 5", b"xx"),
        ]:
            client, server = socket.socketpair()
            with client, server:
                server.sendall(f"HTTP/1.1 200 OK\r\n{header}\r\n\r\n".encode() + body)
                server.shutdown(socket.SHUT_WR)
                result = probe._receive(client, URL, time.monotonic() + 1)
                self.assertEqual(result.status, 200)
                self.assertTrue(result.incomplete)
                self.assertFalse(result.body)

    def test_request_on_an_isolated_socket(self):
        client, server = socket.socketpair()
        with (
            server,
            patch.object(probe, "_connect", return_value=client),
            patch.object(probe, "_pace"),
        ):
            server.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
            result = probe.fetch(URL, HOSTS, time.monotonic() + 2)
            self.assertEqual(result.body, b"OK")
            request = server.recv(1024)
            self.assertIn(b"GET /docs/ HTTP/1.1", request)
            self.assertIn(b"Host: portfolio.example", request)
            self.assertNotIn(b"Authorization", request)
