"""Private temporary bindings and a simulated CLI. Never run the installed client."""

import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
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
        self.enterContext(patch.dict(os.environ, clear=True, HOME=temp, PATH=temp,
                                     SUPROWIRE_STATE_DIR=temp, XDG_STATE_HOME=temp))
        self.profile = self.root / "private"
        self.profile.touch(mode=0o600)
        self.connection = sqlite3.connect(wire.database())
        self.addCleanup(self.connection.close)
        self.connection.executescript("""
            PRAGMA user_version=6;
            CREATE TABLE bindings(agent, host, namespace, agent_id, namespace_id,
                                  profile, generation, session, state, origin);
            CREATE TABLE accounts(namespace, origin);
            CREATE TABLE work_senders(generation);
        """)
        self.connection.execute("INSERT INTO bindings VALUES (?,?,?,?,?,?,?,?,?,?)", (
            ME, "codex", "shop", 11, 22, str(self.profile), str(uuid4()), str(uuid4()), "waiting",
            "https://one.test",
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

    def test_schema_7_keeps_existing_senders_and_contacts(self):
        second = dict(IDENTITY, agent="alice/shop/review", agent_id=12, contacts=[])
        ref = self.fake_directory(f"print({json.dumps(second)!r})")
        self.connection.executescript("""
            PRAGMA user_version=7;
            INSERT INTO accounts VALUES ('shop', 'https://one.test'), ('studio', 'https://two.test');
        """)
        self.assertEqual(self.invoke("directory")["routes"], {self.ref: [PEER], ref: []})
        self.assertEqual(self.invoke("contacts", self.ref)["contacts"], [PEER])
        self.assertEqual(self.connection.execute("PRAGMA user_version").fetchone()[0], 7)

    def test_unsupported_schema_stops_before_contact_lookup(self):
        self.fake('assert sys.argv[1:] == ["status"]; print(\'{"bindings":[]}\')')
        for version in (5, 8):
            with self.subTest(version=version):
                self.connection.execute(f"PRAGMA user_version={version}")
                for args in [("directory",), ("contacts", self.ref)]:
                    self.assertEqual(self.invoke(*args), {"ok": False, "error": "schema"})

    def test_overlapping_organizations_do_not_merge_or_block_other_namespaces(self):
        self.connection.executescript("""
            PRAGMA user_version=7;
            INSERT INTO accounts VALUES ('shop', 'https://two.test');
        """)
        rows = [dict(agent=ME, server=server, client="codex", current=False, project="demo")
                for server in ("https://one.test", "https://two.test")]
        rows.append(dict(agent="alice/studio/code", state="online"))
        self.fake(f"assert sys.argv[1:] == ['status']; print({json.dumps(dict(bindings=rows))!r})")
        result = self.invoke("directory")
        self.assertEqual([row["agent"] for row in result["agents"]], ["alice/studio/code"])
        self.assertEqual(result["ambiguous"], ["shop"])
        self.assertFalse(result["partial"])
        self.assertNotIn("https://", str(result))
        self.assertEqual(result["routes"], {})
        # A previously opened draft cannot bypass the organization check.
        self.assertEqual(self.invoke("send", self.ref, PEER, str(uuid4()), body=b"draft"),
                         {"ok": False, "error": "ambiguous"})

    def test_status_overlap_is_respected_even_if_the_ledger_has_changed(self):
        rows = [dict(agent=ME, client="codex", current=False, project="demo"),
                dict(agent="alice/shop/review", server="https://two.test")]
        self.fake(f"print({json.dumps(dict(bindings=rows))!r})")
        status = self.invoke("status")
        self.assertEqual(status["ambiguous"], ["shop"])
        self.assertEqual(status["agents"], [])

    def test_overlap_is_separate_from_unavailable_accounts_and_hides_server_details(self):
        self.connection.executescript("""
            PRAGMA user_version=7;
            INSERT INTO accounts VALUES ('shop', 'https://two.test'),
                ('default', 'https://one.test'), ('default', 'https://two.test'),
                ('<img src=x>', 'https://one.test'), ('<img src=x>', 'https://two.test');
        """)
        self.fake('print(\'{"bindings":[],"unavailable_accounts":1}\')')
        result = self.invoke("directory")
        self.assertEqual(result["ambiguous"], ["default", "shop"])
        self.assertTrue(result["partial"])
        self.assertEqual(result["unavailable"], 1)
        self.assertNotIn("https://", str(result))
        self.assertNotIn("<img", str(result))

    def test_status_uses_only_declared_origins(self):
        types = ["manual", "generated", "automatic", "secret", None]
        rows = [dict(agent=f"alice/shop/test-{i}", creation_type=origin, state="online")
                for i, origin in enumerate(types)]
        rows.append(dict(agent="alice/shop/codex-0123456789", state="replies_only"))
        self.fake(f"print({json.dumps(dict(bindings=rows))!r})")
        agents = self.invoke("status")["agents"]
        self.assertEqual([a.get("creation_type") for a in agents], types[:3] + [None] * 3)
        self.assertTrue(all("creation_type" not in a for a in agents[3:]))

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
        with self.assertRaisesRegex(wire.WireError, "timeout"):
            wire.client("status", timeout=0.25)
        with self.assertRaisesRegex(wire.WireError, "timeout"):
            wire.client("send", body=b"a" * 64000, timeout=0.25)

    def fake_directory(self, second_script):
        other = "alice/shop/review"
        profile = self.root / "second"
        profile.touch(mode=0o600)
        self.connection.execute("INSERT INTO bindings VALUES (?,?,?,?,?,?,?,?,?,?)", (
            other, "codex", "shop", 12, 22, str(profile), str(uuid4()), str(uuid4()), "waiting",
            "https://one.test",
        ))
        self.connection.commit()
        payload = dict(bindings=[
            dict(agent=a, state="waiting", current=False, client="codex", project="shop")
            for a in (ME, other)
        ] + [dict(agent="alice/shop/remote", state="online", client="codex")])
        self.fake(f"""
if sys.argv[1:] == ["status"]:
    print({json.dumps(payload)!r})
elif sys.argv[1:] == ["--profile", {str(self.profile)!r}, "contacts"]:
    print({json.dumps(IDENTITY)!r})
elif sys.argv[1:] == ["--profile", {str(profile)!r}, "contacts"]:
    {second_script}
else:
    sys.exit(1)
""")
        return other + "@" + wire.sender(other)["pin"]

    def test_directory_keeps_verified_empty_lists(self):
        second = dict(IDENTITY, agent="alice/shop/review", agent_id=12, contacts=[])
        ref = self.fake_directory(f"print({json.dumps(second)!r})")
        status = self.invoke("status")
        result = self.invoke("directory")
        self.assertNotIn("routes", status)
        self.assertEqual(status["agents"], result["agents"])
        self.assertEqual(status["unavailable"], result["unavailable"])
        self.assertEqual(result["routes"], {self.ref: [PEER], ref: []})
        self.assertEqual(result["presence"], {})  # Legacy server
        self.assertFalse(result["partial"])
        self.assertNotIn(str(self.root), str(result))

    def test_presence_is_limited_to_verified_contacts_and_known_states(self):
        second = dict(IDENTITY, agent="alice/shop/review", agent_id=12, contacts=[
            dict(agent=PEER, state="online", client="secret"),
            dict(agent="bob/shop/qa", state="offline"),
            dict(agent="bob/shop/unknown", state="<img src=x>"),
            dict(agent="bob/shop/malformed", state=["online"]),
        ])
        ref = self.fake_directory(f"print({json.dumps(second)!r})")
        result = self.invoke("directory")
        self.assertFalse(result["partial"])
        self.assertEqual(result["presence"], {PEER: "online", "bob/shop/qa": "offline"})
        self.assertEqual(result["routes"][ref], [c["agent"] for c in second["contacts"]])
        self.assertEqual(self.invoke("contacts", ref)["contacts"], result["routes"][ref])
        self.assertNotIn("secret", str(result))
        self.assertNotIn("<img", str(result))
        self.assertNotIn("presence", self.invoke("status"))

    def test_directory_profile_failure_is_local(self):
        # A good identity under the wrong profile must not be used by that sender.
        wrong = dict(IDENTITY, contacts=[dict(agent=PEER, state="online")])
        self.fake_directory(f"print({json.dumps(wrong)!r})")
        result = self.invoke("directory")
        self.assertTrue(result["partial"])
        self.assertEqual(result["presence"], {})
        self.assertEqual(result["routes"], {self.ref: [PEER]})

    def test_directory_deadline_and_reaping(self):
        pidfile = self.root / "child"
        self.fake_directory(f"import os, time; open({str(pidfile)!r}, 'w').write(str(os.getpid())); time.sleep(10)")
        started = time.monotonic()
        with patch.object(wire, "DIRECTORY_SECONDS", 0.75):
            result = wire.directory()
        self.assertLess(time.monotonic() - started, 2.5)
        self.assertTrue(result["partial"])
        self.assertEqual(result["routes"], {self.ref: [PEER]})
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pidfile.read_text()), 0)

    def test_directory_output_budget_preserves_whole_routes(self):
        mains = {f"alice/shop/s{i}": dict(agent=f"alice/shop/s{i}", pin="f" * 64)
                 for i in range(wire.DIRECTORY_PROFILES + 1)}
        summary = dict(agents=[dict(agent=a, sender=True) for a in mains], unavailable=0)
        targets = ["b" * 32 + "/shop/" + f"worker{i:026}" for i in range(wire.MAX_ROWS)]
        with (patch.object(wire, "snapshot", return_value=(summary, mains)),
              patch.object(wire, "contacts", return_value=dict.fromkeys(targets, "online")) as lookup):
            result = wire.directory()
        self.assertTrue(result["partial"])
        self.assertEqual(lookup.call_count, wire.DIRECTORY_PROFILES)
        self.assertLess(len(json.dumps(dict(ok=True, **result), separators=(",", ":"))), 1048576)
        self.assertGreater(len(result["routes"]), 0)
        self.assertLess(len(result["routes"]), wire.DIRECTORY_PROFILES)
        self.assertEqual(result["presence"], dict.fromkeys(targets, "online"))
        for route in result["routes"].values():
            self.assertEqual(route, targets)

    def test_directory_bounds_parallel_workers(self):
        threads = set()
        barrier = threading.Barrier(wire.DIRECTORY_WORKERS, timeout=2)

        def lookup(main, *, timeout):
            threads.add(threading.get_ident())
            barrier.wait()
            return {}

        mains = {f"alice/shop/s{i}": dict(agent=f"alice/shop/s{i}", pin="f" * 64)
                 for i in range(wire.DIRECTORY_WORKERS * 2)}
        summary = dict(agents=[dict(agent=a, sender=True) for a in mains], unavailable=0)
        with (patch.object(wire, "snapshot", return_value=(summary, mains)),
              patch.object(wire, "contacts", side_effect=lookup)):
            result = wire.directory()
        self.assertEqual(len(threads), wire.DIRECTORY_WORKERS)
        self.assertFalse(result["partial"])
        self.assertEqual(len(result["routes"]), len(mains))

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
            cli.assert_called_once_with("--profile", str(self.profile), "contacts", timeout=12)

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
