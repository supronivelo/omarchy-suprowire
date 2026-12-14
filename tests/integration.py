"""Run with python3 -B tests/integration.py and both SuproWire binaries on PATH."""

import base64
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from uuid import uuid4

PLUGIN = Path(__file__).resolve().parents[1]
# A tiny PNG for the fake region picker. No connection to a compositor.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class Integration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = root = Path(temp.name)
        self.env = {
            "PATH": f"{root}:{os.defpath}",
            "HOME": root,
            "XDG_RUNTIME_DIR": root,
            "SUPROWIRE_STATE_DIR": root / "state",
            "LC_ALL": "C.UTF-8",
        }
        for binary in ("suprowire", "suprowire-server"):
            path = shutil.which(binary)
            self.assertTrue(path, f"Put {binary} on PATH")
            (root / binary).symlink_to(Path(path).resolve())
        for name, script in [("slurp", "echo '0,0 1x1'"), ("grim", 'cat "$HOME/sample.png"')]:
            (root / name).write_text("#!/bin/sh\n" + script + "\n")
            (root / name).chmod(0o700)
        (root / "sample.png").write_bytes(PNG)
        server = self.enterContext(subprocess.Popen(
            ["suprowire-server", "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=root, env=self.env, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE,
        ))
        self.addCleanup(server.kill)
        self.assertTrue(select.select([server.stderr], [], [], 10)[0], "Server timeout")
        line = server.stderr.readline().decode().strip()
        self.assertRegex(line, r"^SuproWire listening on 127\.0\.0\.1:\d+$")
        self.url = "http://" + line.split()[-1]
        invite = self.execute("suprowire-server", "bootstrap", "team", "alice", "--url", self.url)
        self.cli("owner", "enroll", text=invite)
        self.cli("owner", "register", "code", "--out", "code", "--visibility", "namespace")
        self.cli("owner", "register", "review", "--out", "review")
        self.cli("owner", "setup")
        invite = self.cli("owner", "namespace", "invite", "bob")["link"]
        self.cli("bob", "enroll", text=invite)
        self.cli("bob", "register", "qa", "--out", "qa", "--visibility", "namespace")
        self.cli("bob", "register", "private", "--out", "private")
        self.cli("code", "connect", CODEX_THREAD_ID=str(uuid4()))

    def execute(self, *args, text="", check=True, **extra):
        result = subprocess.run(args, cwd=self.root, env={**self.env, **extra}, input=text,
                                capture_output=True, encoding="utf-8", timeout=20)
        if check:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def cli(self, profile, *args, **kwargs):
        return json.loads(self.execute("suprowire", "--profile", profile, *args, **kwargs))

    def plugin(self, *args, text="", ok=True, script="wire.py"):
        out = self.execute(sys.executable, "-B", PLUGIN / script, *args, text=text, check=ok)
        result = json.loads(out)
        self.assertIs(result["ok"], ok, result)
        return result

    def test_directory_keeps_namespaces_separate(self):
        # Deliberately reuse both local and remote short names in a second namespace.
        invite = self.execute("suprowire-server", "bootstrap", "studio", "alice", "--url", self.url)
        self.cli("studio", "enroll", text=invite)
        self.cli("studio", "register", "code", "--out", "studio-code")
        self.cli("studio", "register", "review", "--out", "studio-review")
        self.cli("studio", "setup")
        self.cli("studio-code", "connect", CLAUDE_CODE_SESSION_ID=str(uuid4()))

        status = self.plugin("status")
        keys = {r["agent"]: r["agent"] + "@" + r["pin"] for r in status["agents"] if r["sender"]}
        self.assertEqual(set(keys), {"alice/team/code", "alice/studio/code"})
        directory = self.plugin("directory")
        self.assertIs(directory["partial"], False)
        self.assertEqual(directory["agents"], status["agents"])
        self.assertEqual(directory["unavailable"], 0)
        routes = directory["routes"]
        self.assertEqual(set(routes), set(keys.values()))
        self.assertCountEqual(routes[keys["alice/team/code"]], ["alice/team/review", "bob/team/qa"])
        self.assertEqual(routes[keys["alice/studio/code"]], ["alice/studio/review"])
        self.assertEqual(directory["presence"], {
            "alice/team/review": "offline", "bob/team/qa": "offline", "alice/studio/review": "offline",
        })

        # A missing sender profile must not suppress healthy routes or leak stale ones.
        (self.root / "studio-code").unlink()
        partial = self.plugin("directory")
        self.assertIs(partial["partial"], True)
        team = keys["alice/team/code"]
        self.assertEqual(partial["routes"], {team: routes[team]})
        self.assertNotIn("alice/studio/review", partial["presence"])

    def test_teammate_presence_follows_remote_receiver(self):
        # Keep Bob's receiver out of Alice's local pairing ledger.
        remote = dict(SUPROWIRE_STATE_DIR=self.root / "bob-state", CLAUDE_CODE_SESSION_ID=str(uuid4()))
        self.cli("bob", "register", "remote", "--out", "remote", "--visibility", "namespace", **remote)
        self.cli("remote", "connect", **remote)

        def wait_for(expected):
            deadline = time.monotonic() + 10
            while True:
                listing = self.plugin("directory")
                self.assertNotIn("bob/team/private", listing["presence"])
                self.assertFalse(any(row["agent"] == "bob/team/remote" for row in listing["agents"]))
                actual = listing["presence"].get("bob/team/remote")
                if actual == expected or time.monotonic() >= deadline:
                    self.assertEqual(actual, expected)
                    return
                time.sleep(0.1)

        wait_for("offline")
        with subprocess.Popen(["suprowire", "monitor"], cwd=self.root, env={**self.env, **remote},
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL) as receiver:
            try:
                wait_for("online")
            finally:
                receiver.kill()
        wait_for("offline")

    def test_round_trip(self):
        rows = {r["agent"]: r for r in self.plugin("status")["agents"]}
        code = rows["alice/team/code"]
        self.assertTrue(code["local"] and code["sender"])
        self.assertEqual((code["client"], code["state"]), ("codex", "waiting"))
        review = rows["alice/team/review"]
        self.assertFalse(review["local"] or review["sender"])
        self.assertEqual(review["state"], "registered")
        sender = code["agent"] + "@" + code["pin"]
        qa = "bob/team/qa"
        self.assertCountEqual(self.plugin("contacts", sender)["contacts"], ["alice/team/review", qa])
        self.plugin("send", sender, "bob/team/private", str(uuid4()), text="hidden", ok=False)
        stale = sender[:-1] + ("1" if sender.endswith("0") else "0")
        self.plugin("send", stale, qa, str(uuid4()), text="stale", ok=False)
        self.assertEqual(self.plugin("directory")["remembered"], {})

        body = "Zkontroluj prosím #42\n<test> $(echo literal)"
        send = ("send", sender, qa, str(uuid4()))
        mid = self.plugin(*send, text=body)["id"]
        self.assertEqual(self.plugin("directory")["remembered"], {"team": sender})
        self.assertEqual(self.plugin(*send, text=body)["id"], mid)
        message, = self.cli("qa", "inbox")["messages"]
        self.assertEqual((message["id"], message["body"], message["sender"]), (mid, body, code["agent"]))
        self.assertEqual(self.cli("private", "inbox")["messages"], [])
        delivery = ("delivery", sender, mid)
        self.assertEqual(self.plugin(*delivery)["stage"], "saved")
        self.cli("qa", "ack", mid)
        self.assertEqual(self.plugin(*delivery)["stage"], "read")
        self.cli("qa", "reply", message["thread_id"], text="OK")
        self.assertEqual(self.plugin(*delivery)["stage"], "replied")
        self.assertEqual(self.cli("code", "inbox")["messages"][0]["body"], "OK")

        token = self.plugin("region", script="capture.py")["token"]
        self.plugin("send", sender, "alice/team/review", str(uuid4()), token, text="Screenshot")
        self.plugin("discard", token, script="capture.py")
        image, = self.cli("review", "inbox")["messages"][0]["attachments"]
        self.cli("review", "download", image["id"], "--out", "result.png")
        self.assertEqual((self.root / "result.png").read_bytes(), PNG)


if __name__ == "__main__":
    unittest.main()
