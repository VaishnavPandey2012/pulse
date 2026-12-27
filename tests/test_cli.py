import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pulse import probe
from pulse.__main__ import check_page, parser
from pulse.stamp import stamp


class CliTests(unittest.TestCase):
    def cli(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-m", "pulse", *args],
            capture_output=True,
            text=True,
            encoding="utf8",
            env={**__import__("os").environ, "PYTHONUTF8": "1"},
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def test_codes(self):
        for fixture, code in [
            ("match", 0),
            ("stale", 1),
            ("missing", 3),
            ("malformed", 3),
            ("timeout", 4),
            ("outage", 4),
        ]:
            data = json.loads(self.cli("check", "--fixture", fixture, "--json", code=code))
            self.assertTrue(data["simulated"])
            self.assertTrue(data["action"])
            self.assertIn("checked_at", data)
        self.cli("check", "https://example.org/", "--expected", "abc", code=2)

    def test_headless(self):
        output = self.cli("demo", "--headless")
        for text in (
            "HTTP 200",
            "PENDING",
            "MISMATCH",
            "Reopened database",
            "VERIFIED",
            "1 incident resolved",
            "UNVERIFIED",
        ):
            self.assertIn(text, output)

    def test_ci_grace_recovery_and_deadline(self):
        args = parser().parse_args(["check", "--fixture", "stale", "--wait", "45"])
        old = probe.check(probe.DEMO_URL, "rev2", fixture="stale")
        new = probe.check(probe.DEMO_URL, "rev2", fixture="match")
        for last in [old, new]:
            with (
                patch("pulse.__main__.time.monotonic", side_effect=[0, 0, 30, 45]),
                patch("pulse.__main__.time.sleep") as wait,
                patch("pulse.__main__.probe.check", side_effect=[old, old, last]),
            ):
                result = check_page(probe.DEMO_URL, "rev2", args)
                self.assertEqual(result["samples"], 3)
                self.assertEqual(result["verdict"], last["verdict"])
                self.assertEqual([call.args[0] for call in wait.call_args_list], [30, 15])

    def test_ci_does_not_repeat_unreachable_or_blocked(self):
        args = parser().parse_args(["check", "--fixture", "outage", "--wait", "600"])
        failure = probe.check(probe.DEMO_URL, "rev2", fixture="outage")
        for answer in [failure, failure | {"verdict": "unverified", "reachability": "unknown"}]:
            with (
                patch("pulse.__main__.time.sleep") as wait,
                patch("pulse.__main__.probe.check", return_value=answer),
            ):
                self.assertEqual(check_page(probe.DEMO_URL, "rev2", args)["samples"], 1)
                wait.assert_not_called()
        args.wait = 601
        with self.assertRaisesRegex(ValueError, "600"):
            check_page(probe.DEMO_URL, "rev2", args)

    def test_stamp_build_output_and_rollback(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "index.html"
            file = Path(folder) / "revision.txt"
            script = (
                """<script>const text='</head><meta name="pulse-revision" content="old">'</script>"""
            )
            source = f"<html>\n<head>{script}\n</head><body>Keep this</body></html>"
            page.write_text(source, encoding="utf8")
            for revision in ("old", "new", "old"):
                stamp(page, revision, file)
                self.assertEqual(file.read_text().strip(), revision)
                self.assertIn(script, page.read_text())
                self.assertIn(f'content="{revision}">\n</head>', page.read_text())
            for broken in (
                "<body></head>",
                '<body><meta name="pulse-revision" content="x"></body>',
                "<head></head><head></head>",
            ):
                page.write_text(broken)
                with self.assertRaises(ValueError):
                    stamp(page, "test")
                self.assertEqual(page.read_text(), broken)
