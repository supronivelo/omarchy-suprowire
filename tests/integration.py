"""Run with python3 -B tests/integration.py and both SuproWire 3.0 binaries on PATH.

Set SUPROWIRE_LEGACY_BIN to a directory with a 2.x suprowire client to check the update prompt.
"""

import base64
from contextlib import closing
import json
import os
from pathlib import Path
import select
import shutil
import sqlite3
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


def sandbox(case):
    """A private home directory with only the given environment."""
    temp = tempfile.TemporaryDirectory()
    case.addCleanup(temp.cleanup)
    root = Path(temp.name)
    case.env = {
        "PATH": f"{root}:{os.defpath}",
        "HOME": root,
        "XDG_RUNTIME_DIR": root,
        "XDG_CONFIG_HOME": root / ".config",
        "XDG_DATA_HOME": root / ".local/share",
        "XDG_STATE_HOME": root / ".local/state",
        "CODEX_HOME": root / ".codex",
        "CLAUDE_CONFIG_DIR": root / ".claude",
        "SUPROWIRE_STATE_DIR": root / "state",
        "LC_ALL": "C.UTF-8",
    }
    return root


class Integration(unittest.TestCase):
    def setUp(self):
        self.root = root = sandbox(self)
        for binary in ("suprowire", "suprowire-server"):
            path = shutil.which(binary)
            self.assertTrue(path, f"Put {binary} on PATH")
            (root / binary).symlink_to(Path(path).resolve())
        version = self.execute("suprowire", "--version").split()[1]
        self.assertGreaterEqual(tuple(map(int, version.split("-")[0].split("."))), (3, 0, 0), version)
        for name, script in [("slurp", "echo '0,0 1x1'"), ("grim", 'cat "$HOME/sample.png"')]:
            (root / name).write_text("#!/bin/sh\n" + script + "\n")
            (root / name).chmod(0o700)
        (root / "sample.png").write_bytes(PNG)
        self.url = self.start_server()
        invite = self.execute("suprowire-server", "bootstrap", "team", "alice", "--url", self.url)
        self.cli("owner", "internal", "enroll", text=invite)
        self.cli("owner", "internal", "register", "code", "--out", "code", "--visibility", "shared")
        self.cli("owner", "internal", "register", "review", "--out", "review")
        self.cli("owner", "internal", "setup")
        invite = self.cli("owner", "workspace", "invite", "bob")["link"]
        self.cli("bob", "internal", "enroll", text=invite)
        self.cli("bob", "internal", "register", "qa", "--out", "qa", "--visibility", "shared")
        self.cli("bob", "internal", "register", "private", "--out", "private")
        self.thread = str(uuid4())
        self.cli("code", "connect", CODEX_THREAD_ID=self.thread)

    def start_server(self, **extra):
        server = self.enterContext(subprocess.Popen(
            ["suprowire-server", "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=self.root, env={**self.env, **extra}, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE,
        ))
        self.addCleanup(server.kill)
        self.assertTrue(select.select([server.stderr], [], [], 10)[0], "Server timeout")
        line = server.stderr.readline().decode().strip()
        self.assertRegex(line, r"^SuproWire listening on 127\.0\.0\.1:\d+$")
        return "http://" + line.split()[-1]

    def schema(self):
        db = self.root / "state/bindings.db"
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            return conn.execute("PRAGMA user_version").fetchone()[0]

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

    def chat(self, session, *args):
        """Run a command in a Claude Code session, as an agent would."""
        return json.loads(self.execute("suprowire", *args, CLAUDE_CODE_SESSION_ID=session))

    def test_local_questions_open_the_original_chat_without_resolving(self):
        empty = dict(ok=True, count=0, questions=[])
        self.assertEqual(self.plugin("questions", "list"), empty)

        # Never launch a real desktop application, notification or chat.
        for opener in ("xdg-open", "open"):
            script = self.root / opener
            script.write_text('#!/bin/sh\nprintf "%s" "$1" >"$HOME/destination"\n')
            script.chmod(0o700)
        for notifier in ("notify-send", "osascript"):
            script = self.root / notifier
            script.write_text('#!/bin/sh\n: >"$HOME/notification"\n')
            script.chmod(0o700)
        with subprocess.Popen(
            ["suprowire", "internal", "mcp", "--paired", "codex"], cwd=self.root,
            env={**self.env, "SUPROWIRE_DND": "1"}, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        ) as proc:
            def call(method, params, rid):
                message = dict(jsonrpc="2.0", method=method, params=params)
                if rid:
                    message["id"] = rid
                proc.stdin.write((json.dumps(message) + "\n").encode())
                proc.stdin.flush()
                if rid:
                    self.assertTrue(select.select([proc.stdout], [], [], 10)[0], "MCP timeout")
                    response = json.loads(proc.stdout.readline())
                    self.assertEqual(response.get("id"), rid)
                    self.assertIn("result", response)
                    self.assertFalse(response["result"].get("isError"), response)

            try:
                call("initialize", {"protocolVersion": "2025-11-25"}, 1)
                call("notifications/initialized", {}, None)
                ask = dict(_meta=dict(threadId=self.thread), name="suprowire_ask_user",
                           arguments=dict(question="Keep the draft?"))
                call("tools/call", ask, 2)
                call("tools/call", ask, 3)
                self.assertEqual(self.plugin("questions", "count"), dict(ok=True, count=1, questions=[]))
                row, = self.plugin("questions", "list")["questions"]
                self.assertEqual((row["question"], row["agent"]), ("Keep the draft?", "alice/team/code"))
                self.assertTrue(self.plugin("questions", "open", row["id"])["opened"])
                self.assertEqual((self.root / "destination").read_text(), f"codex://threads/{self.thread}")
                self.assertEqual(self.plugin("questions", "list")["questions"], [row])
                call("tools/call", dict(_meta=ask["_meta"], name="suprowire_questions",
                                        arguments=dict(action="resolve", id=row["id"])), 4)
                self.assertEqual(self.plugin("questions", "list"), empty)
                self.plugin("questions", "open", row["id"], ok=False)
                ask["arguments"] = dict(question="Private detail", host_only=True)
                call("tools/call", ask, 5)
                private, = self.plugin("questions", "list")["questions"]
                self.assertNotIn("Private detail", str(private))
                self.assertFalse((self.root / "notification").exists())
            finally:
                proc.kill()

    def test_same_workspace_on_two_servers_blocks_stale_draft(self):
        before = self.plugin("directory")
        sender, = before["routes"]
        self.assertIn("bob/team/qa", before["routes"][sender])

        # The second account has no local chat. Its workspace still conflicts.
        other = dict(SUPROWIRE_DB=self.root / "other/suprowire.sqlite3")
        url = self.start_server(**other)
        invite = self.execute("suprowire-server", "bootstrap", "team", "alice", "--url", url, **other)
        self.cli("other-owner", "internal", "enroll", text=invite)
        self.cli("other-owner", "internal", "register", "code", "--out", "other-code")
        self.cli("other-owner", "internal", "setup")
        overlap = self.plugin("directory")
        self.assertEqual(overlap["ambiguous"], ["team"])
        self.assertFalse(overlap["partial"])
        self.assertEqual(overlap["agents"], [])
        self.assertEqual(overlap["routes"], {})
        self.assertEqual(overlap["presence"], {})
        error = self.plugin("send", sender, "bob/team/qa", str(uuid4()), text="stale draft", ok=False)
        self.assertEqual(error["error"], "ambiguous")
        self.assertEqual(self.cli("qa", "inbox")["messages"], [])

    def test_directory_keeps_workspaces_separate(self):
        # Deliberately reuse both local and remote short names in a second workspace.
        invite = self.execute("suprowire-server", "bootstrap", "studio", "alice", "--url", self.url)
        self.cli("studio", "internal", "enroll", text=invite)
        self.cli("studio", "internal", "register", "code", "--out", "studio-code")
        self.cli("studio", "internal", "register", "review", "--out", "studio-review")
        self.cli("studio", "internal", "setup")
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
        self.cli("bob", "internal", "register", "remote", "--out", "remote", "--visibility", "shared", **remote)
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
                    return listing
                time.sleep(0.1)

        wait_for("offline")
        with subprocess.Popen(["suprowire", "internal", "monitor"], cwd=self.root, env={**self.env, **remote},
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL) as receiver:
            try:
                # A teammate's chat says Claude Code, never which computer runs it.
                labels = wait_for("online").get("labels", {})
                self.assertEqual(labels.get("bob/team/remote"), {"client": "claude"})
            finally:
                receiver.kill()
        wait_for("offline")

    def test_pairing_guide_command_gives_a_new_chat_a_sender(self):
        invite = self.execute("suprowire-server", "bootstrap", "studio", "alice", "--url", self.url)
        self.cli("studio", "internal", "enroll", text=invite)
        self.cli("studio", "internal", "register", "review", "--out", "studio-review")
        self.cli("studio", "internal", "setup")
        before = self.plugin("directory")
        self.assertFalse(any(r["sender"] and r["agent"].startswith("alice/studio/") for r in before["agents"]))

        # The exact command from Model.setupCommand, run in the chosen chat.
        session = str(uuid4())
        self.chat(session, "connect", "--workspace", "studio")
        rows = [r for r in self.plugin("status")["agents"] if r["agent"].startswith("alice/studio/")]
        sender, = [r for r in rows if r["sender"]]
        self.assertRegex(sender["agent"], r"^alice/studio/claude-[0-9a-f]{10}$")
        self.assertEqual((sender["client"], sender["visibility"]), ("claude", "shared"))
        after = self.plugin("directory")
        self.assertEqual(after["routes"][sender["agent"] + "@" + sender["pin"]], ["alice/studio/review"])
        self.assertEqual(self.schema(), 8)

    def test_status_reports_ready_paused_and_offline_chats(self):
        session = str(uuid4())
        self.cli("owner", "internal", "register", "claude", "--out", "claude")
        self.cli("claude", "connect", CLAUDE_CODE_SESSION_ID=session)

        def states():
            return {r["agent"]: r for r in self.plugin("status")["agents"]}

        chat = states()["alice/team/claude"]
        self.assertEqual(chat["state"], "offline")
        self.assertIn("Reopen this Claude Code session", chat["next_step"])
        with subprocess.Popen(["suprowire", "internal", "monitor"], cwd=self.root,
                              env={**self.env, "CLAUDE_CODE_SESSION_ID": session},
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL) as receiver:
            try:
                deadline = time.monotonic() + 10
                while (chat := states()["alice/team/claude"])["state"] != "ready":
                    self.assertLess(time.monotonic(), deadline, chat)
                    time.sleep(0.1)
                self.assertNotIn("next_step", chat)
            finally:
                receiver.kill()
        self.chat(session, "pause", "--for", "1h")
        chat = states()["alice/team/claude"]
        self.assertEqual(chat["state"], "paused")
        self.assertIn("suprowire resume", chat["next_step"])
        self.chat(session, "resume")
        self.assertNotEqual(states()["alice/team/claude"]["state"], "paused")

    def test_round_trip(self):
        rows = {r["agent"]: r for r in self.plugin("status")["agents"]}
        code = rows["alice/team/code"]
        self.assertTrue(code["local"] and code["sender"])
        # Without the SuproWire service, mail for this Codex chat waits on the server.
        self.assertEqual((code["client"], code["state"], code["visibility"]), ("codex", "offline", "shared"))
        self.assertIn("suprowire install codex", code["next_step"])
        review = rows["alice/team/review"]
        self.assertFalse(review["local"] or review["sender"])
        self.assertEqual((review["state"], review["visibility"]), ("offline", "private"))
        self.assertNotIn("next_step", review)
        # No chat has reported what it is doing yet.
        self.assertEqual(self.plugin("activity"), dict(ok=True, activity={}))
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


@unittest.skipUnless(os.getenv("SUPROWIRE_LEGACY_BIN"), "Set SUPROWIRE_LEGACY_BIN to test a 2.x client")
class OlderClient(unittest.TestCase):
    def test_only_the_version_is_asked_and_every_request_shows_the_update_prompt(self):
        root = sandbox(self)
        legacy = (Path(os.environ["SUPROWIRE_LEGACY_BIN"]) / "suprowire").resolve(strict=True)
        # Record every call, then let the real older client answer it.
        wrapper = root / "suprowire"
        wrapper.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >>"$HOME/calls"\nexec "{legacy}" "$@"\n')
        wrapper.chmod(0o700)
        ref = "alice/team/code@" + "a" * 64
        qid = str(uuid4())
        requests = [("status",), ("directory",), ("activity",), ("questions", "list"), ("questions", "count"),
                    ("questions", "open", qid), ("contacts", ref), ("delivery", ref, qid),
                    ("delivery", ref, qid, "bob/team/qa"), ("send", ref, "bob/team/qa", qid)]
        for args in requests:
            result = subprocess.run([sys.executable, "-B", PLUGIN / "wire.py", *args], cwd=root,
                                    env=self.env, input="draft", capture_output=True, encoding="utf-8",
                                    timeout=20)
            self.assertEqual(json.loads(result.stdout), dict(ok=False, error="update_required"), args)
        self.assertEqual((root / "calls").read_text().splitlines(), ["--version"] * len(requests))
        self.assertFalse((root / "state").exists())


if __name__ == "__main__":
    unittest.main()
