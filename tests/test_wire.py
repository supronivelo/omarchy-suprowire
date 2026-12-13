"""Private temporary bindings and a simulated CLI. Never run the installed client."""

import io
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import wire


ME = "alice/shop/code"
PEER = "bob/shop/api"
IDENTITY = dict(agent=ME, namespace="shop", agent_id=11, namespace_id=22, contacts=[dict(agent=PEER)])


class WireTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp)
        self.enterContext(patch.dict(os.environ, HOME=temp, PATH=temp, SUPROWIRE_STATE_DIR=temp))
        self.profile = self.root / "private"
        self.profile.touch(mode=0o600)
        self.connection = sqlite3.connect(wire.database())
        self.addCleanup(self.connection.close)
        self.connection.executescript("""
            PRAGMA user_version=6;
            CREATE TABLE bindings(agent, host, namespace, agent_id, namespace_id,
                                  profile, generation, session, state);
            CREATE TABLE work_senders(generation);
        """)
        self.connection.execute("INSERT INTO bindings VALUES (?,?,?,?,?,?,?,?,?)", (
            ME, "codex", "shop", 11, 22, str(self.profile), str(uuid4()), str(uuid4()), "waiting",
        ))
        self.connection.commit()
        self.ref = ME + "@" + wire.sender(ME)["pin"]

    def fake(self, script):
        path = self.root / "suprowire"
        path.write_text(f"#!{sys.executable}\nimport sys\n{script}\n")
        path.chmod(0o700)

    def invoke(self, *args, body=b""):
        proc = subprocess.run([sys.executable, "-B", wire.__file__, *args],
                              input=body, timeout=5, capture_output=True, check=True)
        self.assertEqual(proc.stderr, b"")
        return json.loads(proc.stdout)

    def test_missing_and_no_untrusted_errors(self):
        self.assertEqual(self.invoke("status"), {"ok": False, "error": "missing"})
        for script in [
            "sys.exit('<b>private detail</b>')",
            "print('<img src=x>')",
            "print('x' * 1100000)",
            'print(\'{"bindings":[{"agent":"<img src=x>"}]}\')',
        ]:
            self.fake(script)
            self.assertEqual(self.invoke("status"), {"ok": False, "error": "failed"})

    def test_status_filtering(self):
        local = dict(agent=ME, state="online", route="queue_ready", current=False,
                     client="codex", project="<img src=x>\u202e", thread="secret thread link")
        remote = dict(agent="alice/shop/review", client="claude", state="offline")
        payload = dict(bindings=[local, remote], unavailable_accounts=1)
        self.fake(f"print({json.dumps(payload)!r})")
        result = self.invoke("status")
        self.assertEqual(result["unavailable"], 1)
        here, there = result["agents"]
        self.assertTrue(here["sender"])
        self.assertEqual(here["project"], "img src=x")
        self.assertEqual(here["pin"], self.ref.split("@")[1])
        self.assertFalse(there["local"] or there["sender"])
        self.assertNotIn("secret", str(result))
        self.assertNotIn(str(self.root), str(result))
        self.assertEqual(self.connection.execute("PRAGMA user_version").fetchone()[0], 6)

    def test_binding_changes(self):
        with self.assertRaisesRegex(wire.WireError, "sender"):
            wire.sender(ME + "@")
        self.connection.execute("UPDATE bindings SET generation=?", (str(uuid4()),))
        self.connection.commit()
        with self.assertRaisesRegex(wire.WireError, "sender"):
            wire.sender(self.ref)
        self.connection.execute("INSERT INTO work_senders SELECT generation FROM bindings")
        self.connection.commit()
        with self.assertRaisesRegex(wire.WireError, "sender"):
            wire.sender(ME)

    def test_slow_client_times_out(self):
        self.fake("import time; time.sleep(10)")
        handler = signal.signal(signal.SIGALRM, wire.expired)
        self.addCleanup(signal.signal, signal.SIGALRM, handler)
        with self.assertRaisesRegex(wire.WireError, "timeout"):
            wire.client("status", timeout=1)

    def test_ambiguous_binding(self):
        self.connection.execute("INSERT INTO bindings SELECT * FROM bindings")
        self.connection.commit()
        with self.assertRaisesRegex(wire.WireError, "sender"):
            wire.sender(ME)

    def test_profile_changes_between_contact_check_and_send(self):
        def replace(*args, **kwargs):
            self.profile.unlink()
            self.profile.write_text("changed")
            return IDENTITY

        with patch.object(wire, "client", side_effect=replace) as cli, patch.object(sys, "stdin") as stdin:
            stdin.buffer = io.BytesIO(b"private")
            with self.assertRaisesRegex(wire.WireError, "sender"):
                wire.send(self.ref, PEER, str(uuid4()))
            cli.assert_called_once_with("--profile", str(self.profile), "contacts")

    def test_contact_and_identity_validation(self):
        for fields, code in [
            (dict(agent_id=12), "sender"), (dict(namespace_id=23), "sender"),
            (dict(agent="bob/shop/code"), "sender"),
            (dict(contacts=[dict(agent="bob/api")]), "failed"),
            (dict(contacts=[dict(agent="<img src=x>")]), "failed"),
            (dict(contacts=[]), "recipient"),
        ]:
            with patch.object(wire, "client", return_value=IDENTITY | fields), patch.object(sys, "stdin") as stdin:
                stdin.buffer = io.BytesIO(b"private")
                with self.assertRaisesRegex(wire.WireError, code):
                    wire.send(self.ref, PEER, str(uuid4()))

    def test_body_constraints(self):
        for body in [b"", b" ", b"a\0b", b"\xff", b"a" * 16001]:
            result = self.invoke("send", self.ref, PEER, str(uuid4()), body=body)
            self.assertEqual(result, {"ok": False, "error": "message"})

    def test_send_body_stays_on_stdin_and_lost_receipt_is_uncertain(self):
        key, mid = str(uuid4()), str(uuid4())
        body = '$(whoami)\n<img src=x> Žluťoučký'.encode()
        receipt = dict(message=dict(sender=ME, recipient=PEER, id=mid, body="secret"))
        self.fake(f"""
if sys.argv[3] == 'contacts':
    print({json.dumps(IDENTITY)!r})
else:
    assert sys.argv[3:] == ['send', {PEER!r}, '--idempotency-key', {key!r}]
    assert sys.stdin.buffer.read() == {body!r}
    print({json.dumps(receipt)!r})
""")
        args = ("send", self.ref, PEER, key)
        self.assertEqual(self.invoke(*args, body=body), {"ok": True, "id": mid})
        self.assertEqual(self.invoke(*args, body=b"different"), {"ok": False, "error": "uncertain"})

    def test_delivery_matches_exact_message(self):
        mid = str(uuid4())
        report = dict(message_id=mid, delivered_at="2026-01-02T03:04:05+00:00")
        with patch.object(wire, "client", return_value=report):
            self.assertEqual(wire.delivery(self.ref, mid), {"stage": "delivered"})
            with self.assertRaises(wire.WireError):
                wire.delivery(self.ref, str(uuid4()))


if __name__ == "__main__":
    unittest.main()
