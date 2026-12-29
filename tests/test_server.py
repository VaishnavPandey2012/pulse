import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from pulse.server import OwnerServer
from pulse.service import Service
from pulse.store import Store


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        (self.path / "index.html").write_text("Pulse")
        web = patch("pulse.server.WEB", self.path)
        web.start()
        self.addCleanup(web.stop)
        store = Store(self.path / "server.db")
        self.addCleanup(store.close)
        self.server = OwnerServer(Service(store, []), 0)
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.02,))
        self.thread.start()
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.shutdown)
        self.headers = {"Content-Type": "application/json", "Origin": self.server.url, "X-Pulse": "1"}

    def request(self, path, body=None, code=200, **headers):
        c = http.client.HTTPConnection(self.server.host, timeout=4)
        try:
            c.request(
                "GET" if body is None else "POST",
                path,
                body=json.dumps(body) if body is not None else None,
                headers=self.headers | headers,
            )
            r = c.getresponse()
            data = r.read()
            self.assertEqual(r.status, code, data)
            if r.getheader("Set-Cookie"):
                self.assertIn("SameSite=Strict", r.getheader("Set-Cookie"))
                self.assertIn("HttpOnly", r.getheader("Set-Cookie"))
                self.headers["Cookie"] = r.getheader("Set-Cookie").split(";")[0]
            return json.loads(data) if r.getheader("Content-Type") == "application/json" else data
        finally:
            c.close()

    def test_session_origin_host_public_and_traversal(self):
        self.request("/api/health", code=503)
        self.request("/status")
        self.assertNotIn("Cookie", self.headers)
        self.request("/api/state", code=403)
        self.request("/", Host="other.example", code=403)
        self.request("/../pulse/__init__.py", code=404)
        self.request("/")
        self.request("/api/demo", {}, code=403, Origin="https://other.example")
        self.request("/api/demo", {}, code=403, **{"X-Pulse": "0"})
        self.request("/api/demo", {"step": "x" * 9000}, code=413)
        self.request(
            "/api/monitors", {"name": "Private", "url": "http://127.0.0.1/", "expected": "abc"}, code=400
        )
        self.assertEqual(self.request("/api/public"), {"sites": []})

    def test_launch_media_seeking_is_scoped_to_static_video(self):
        media = self.path / "media"
        media.mkdir()
        (media / "demo.mp4").write_bytes(b"0123456789")
        (media / "demo.vtt").write_bytes(b"WEBVTT")
        self.assertEqual(self.request("/media/demo.mp4"), b"0123456789")
        self.assertEqual(self.request("/media/demo.vtt", Range="bytes=1-3"), b"WEBVTT")
        for value, expected in (
            ("0-1", b"01"),
            ("4-6", b"456"),
            ("8-", b"89"),
            ("-3", b"789"),
            ("8-12", b"89"),
        ):
            result = self.request("/media/demo.mp4", code=206, Range=f"bytes={value}")
            self.assertEqual(result, expected)
        for value in ("10-", "7-1", "-0"):
            self.request("/media/demo.mp4", code=416, Range=f"bytes={value}")
        self.request("/media/../demo.mp4", code=404)
        self.assertNotIn("Cookie", self.headers)

    def test_api_lifecycle(self):
        self.request("/")
        self.request("/api/demo", {"step": "start"})
        result = self.request("/api/demo", {"step": "advance"})
        m = result["monitors"][0]
        self.assertEqual(m["latest"]["verdict"], "mismatch")
        path = f"/api/monitors/{m['id']}/"
        self.request(path + "pause", {})
        self.request(path + "check", {}, code=400)
        self.request(path + "resume", {})
        self.request(path + "check", {})
        self.request("/api/demo", {"step": "recover"})
        self.assertTrue(self.request("/api/state")["monitors"][0]["incidents"][0]["closed_at"])
        self.request(path + "delete", {}, code=400)
        self.assertFalse(self.request(path + "delete", {"confirm": True})["monitors"])

    def test_session_scope_and_request_metadata(self):
        self.request("/")
        session = self.headers["Cookie"]
        self.assertTrue(session.startswith(f"pulse_{self.server.server_port}="))
        self.request("/api/state", code=403, Cookie=session + "; " + session)
        self.request("/api/state", code=403, **{"Sec-Fetch-Site": "cross-site"})
        self.request("/api/state", **{"Sec-Fetch-Site": "same-origin"})
        self.request("/api/demo", {}, code=400, **{"Content-Length": "00"})
        self.assertEqual(self.request("/api/state")["monitors"], [])
