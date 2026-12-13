"""Only simulated Wayland commands are reachable during these tests."""

import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import capture


PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUB"
    "AScY42YAAAAASUVORK5CYII="
)


class CaptureTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        env = patch.dict(os.environ, PATH=temp.name, XDG_RUNTIME_DIR=temp.name)
        env.start()
        self.addCleanup(env.stop)

    def fake(self, name, script):
        path = self.tmp / name
        path.write_text(f"#!{sys.executable}\nimport sys\n{script}\n")
        path.chmod(0o700)

    def invoke(self, *args):
        p = subprocess.run([sys.executable, "-B", capture.__file__, *args],
                           timeout=5, capture_output=True, check=True)
        self.assertEqual(p.stderr, b"")
        return json.loads(p.stdout)

    def test_explicit_clipboards(self):
        self.fake("wl-paste", """
assert sys.argv[1:4] == ['--no-newline', '--type', 'text']
sys.stdout.write('výběr' if '--primary' in sys.argv else '<img src=x> "quoted"')
""")
        self.assertEqual(self.invoke("selection"), {"ok": True, "text": "výběr"})
        self.assertEqual(self.invoke("clipboard"), {"ok": True, "text": '<img src=x> "quoted"'})

    def test_clipboard_limits_and_errors(self):
        self.assertEqual(self.invoke("clipboard")["error"], "missing_tool")
        for raw, code in [(b"", "no_text"), (b"a\x00b", "no_text"), (b"\xff", "no_text"),
                          (b"x" * 16001, "too_large"), (b"x" * 65000, "too_large")]:
            self.fake("wl-paste", f"sys.stdout.buffer.write({raw!r})")
            self.assertEqual(self.invoke("clipboard"), {"ok": False, "error": code})

    def test_timeout(self):
        self.fake("blocked", "import time; time.sleep(5)")
        with self.assertRaisesRegex(capture.CaptureError, "timeout"):
            capture.output(["blocked"], 100, .1, "failed")

    def test_region_lifecycle(self):
        self.fake("slurp", "print('-10,20 1x1')")
        self.fake("grim", f"""
assert sys.argv[sys.argv.index('-g') + 1] == '-10,20 1x1'
sys.stdout.buffer.write({PIXEL!r})
""")
        result = self.invoke("region")
        self.assertTrue(result["ok"])
        token = result["token"]
        self.assertRegex(token, "^[a-f0-9]{32}$")
        path = capture.screenshot_path(token)
        self.assertEqual(str(path), result["path"])
        self.assertEqual(path.read_bytes(), PIXEL)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        for _ in range(2):
            self.assertEqual(self.invoke("discard", token), {"ok": True})
        self.assertFalse(path.parent.exists())
        with self.assertRaises(capture.CaptureError):
            capture.screenshot_path(token)

    def test_invalid_region_does_not_run_grim(self):
        for command, code in [("sys.exit(1)", "cancelled"),
                              ("print('1,2 1x1; bad')", "cancelled"),
                              ("print('1,2 9000x9000')", "too_large")]:
            self.fake("slurp", command)
            self.assertEqual(self.invoke("region")["error"], code)
        self.fake("slurp", "print('0,0 1x1')")
        self.fake("grim", "print('not a PNG')")
        self.assertEqual(self.invoke("region")["error"], "capture_failed")
        self.fake("grim", "sys.stdout.buffer.write(b'x' * 4200000)")
        self.assertEqual(self.invoke("region")["error"], "too_large")
        self.assertFalse(list(capture.root().iterdir()))

    def test_path_escape_links_and_cleanup(self):
        token = "b" * 32
        outside = self.tmp / "region.png"
        outside.write_bytes(PIXEL)
        outside.chmod(0o600)
        folder = capture.root() / token
        folder.symlink_to(self.tmp)
        for bad in [token, "../", str(outside), "", "A" * 32]:
            with self.assertRaises(capture.CaptureError):
                capture.screenshot_path(bad)
            self.assertEqual(self.invoke("discard", bad)["error"], "invalid_capture")
        folder.unlink()
        folder.mkdir(mode=0o700)
        path = folder / "region.png"
        path.symlink_to(outside)
        with self.assertRaises(capture.CaptureError):
            capture.screenshot_path(token)
        path.unlink()
        path.hardlink_to(outside)
        with self.assertRaises(capture.CaptureError):
            capture.screenshot_path(token)
        os.utime(folder, (1, 1))
        capture.prune(capture.root())
        self.assertFalse(folder.exists())
        self.assertEqual(outside.read_bytes(), PIXEL)

    def test_nonprivate_runtime(self):
        self.tmp.chmod(0o755)
        self.assertEqual(self.invoke("region")["error"], "invalid_capture")


if __name__ == "__main__":
    unittest.main()
