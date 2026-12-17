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
TARGET = "alice/studio/code"
REMOTE = dict(IDENTITY, contacts=[dict(agent=TARGET, state="online")], truncated=False)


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

    def test_attention_only_reads_local_questions_and_closes_to_a_count(self):
        first = dict(id=str(uuid4()), agent=ME, client="codex", project="demo",
                     question="Can we ship if latency < 5 ms?", created_at=1797429470000)
        second = dict(id=str(uuid4()), agent="alice/review", client="claude", project="docs",
                      question="Show <b>literal</b>?", created_at=first["created_at"] + 1)
        rows = [dict(second, project="/private/repos/docs", question=" Show \n<b>literal</b>?\u202e",
                     link="https://private.test", session="private-id", command="sh"), first]
        self.fake(f"""
if sys.argv[1:] == ["--version"]:
    print("suprowire 2.1.0")
else:
    assert sys.argv[1:] == ["attention", "list"]
    print({json.dumps(dict(questions=rows))!r})
""")
        # A local read works even if the directory database is absent or unreadable.
        self.connection.execute("PRAGMA user_version=9")
        self.assertEqual(self.invoke("attention", "count"), dict(ok=True, count=2, questions=[]))
        self.assertEqual(self.invoke("attention", "list"), dict(ok=True, count=2, questions=[first, second]))

    def test_attention_without_supported_cli_is_quiet_only_on_known_older_versions(self):
        for version in ("1.7.0", "2.0.1"):
            self.fake(f'assert sys.argv[1:] == ["--version"]; print("suprowire {version}")')
            self.assertEqual(self.invoke("attention", "list"), dict(ok=True, count=0, questions=[]))
        for version in ("2.1.0", "2.2.0", "unexpected"):
            self.fake(f'assert sys.argv[1:] == ["--version"]; print("suprowire {version}")')
            self.assertEqual(self.invoke("attention", "count"), dict(ok=False, error="failed"))

    def test_attention_detects_upgrade_and_uses_one_process_per_successful_poll(self):
        question = dict(id=str(uuid4()), agent=ME, client="codex", project="demo",
                        question="Continue?", created_at=1797429470000)
        active = json.dumps(dict(questions=[question])).encode()
        results = [wire.WireError("failed"), b"suprowire 2.0.1", active, active]
        with patch.object(wire, "output", side_effect=results) as run:
            self.assertEqual(wire.attention(False), dict(count=0, questions=[]))
            self.assertEqual(wire.attention(False), dict(count=1, questions=[]))
            self.assertEqual(wire.attention(True), dict(count=1, questions=[question]))
        listing = ("attention", "list")
        self.assertEqual([call.args for call in run.call_args_list], [listing, ("--version",), listing, listing])

    def test_attention_timeout_does_not_trigger_a_version_check(self):
        with patch.object(wire, "output", side_effect=wire.WireError("timeout")) as run:
            with self.assertRaisesRegex(wire.WireError, "timeout"):
                wire.attention(False)
            run.assert_called_once_with("attention", "list", timeout=3, body=b"")

    def test_attention_rejects_malformed_or_ambiguous_queue(self):
        row = dict(id=str(uuid4()), agent=ME, client="codex", project="demo",
                   question="Continue?", created_at=1797429470000)
        with patch.object(wire, "client_supports", return_value=True):
            for rows in [None, "bad", [None], [row, row], [dict(row, id="--help")],
                         [dict(row, agent="alice/shop;rm")], [dict(row, client="cmd")],
                         [dict(row, created_at=True)], [dict(row, created_at=-1)],
                         [dict(row, project={})], [dict(row, question="\0\u202e")]]:
                with self.subTest(rows=rows), patch.object(wire, "client", return_value=dict(questions=rows)):
                    with self.assertRaises(wire.WireError):
                        wire.run(["attention", "list"])

    def test_attention_open_forwards_only_a_canonical_id_and_filters_the_result(self):
        qid = str(uuid4())
        for opened in (True, False):
            answer = dict(opened=opened, project="/private", url="https://private.test")
            self.fake(f'assert sys.argv[1:] == ["attention", "open", "{qid}"]; print({json.dumps(answer)!r})')
            self.assertEqual(self.invoke("attention", "open", qid), dict(ok=True, opened=opened))
        self.fake('print(\'{"opened":"true","error":"private text"}\')')
        self.assertEqual(self.invoke("attention", "open", qid), dict(ok=False, error="failed"))
        with patch.object(wire, "client") as cli:
            for args in [["open", "--help"], ["open", qid + ";cmd"], ["open", qid, "/tmp"], ["resolve", qid]]:
                with self.assertRaises(wire.WireError):
                    wire.run(["attention", *args])
            cli.assert_not_called()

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

    def test_activity_is_scoped_to_the_current_generation_and_pin(self):
        main = wire.sender(ME)
        row = dict(agent=ME, client="codex", generation=main["generation"],
                   activity="waiting", activity_reason="approval", session="private", text="private")
        self.fake(f'assert sys.argv[1:] == ["activity"]; print({json.dumps(dict(bindings=[row]))!r})')
        self.assertEqual(self.invoke("activity"), dict(ok=True, activity={
            main["pin"]: dict(activity="waiting", activity_reason="approval")}))
        self.connection.execute("UPDATE bindings SET generation=?", (str(uuid4()),))
        self.connection.commit()
        self.assertEqual(self.invoke("activity"), dict(ok=True, activity={}))

    def test_sleeping_requires_an_explicit_report(self):
        main = wire.sender(ME)
        for state in ("unknown", "sleeping"):
            row = dict(agent=ME, client="codex", generation=main["generation"],
                       activity=state, activity_reason="not_loaded")
            with patch.object(wire, "client", return_value=dict(bindings=[row])):
                self.assertEqual(wire.activity()["activity"][main["pin"]]["activity"], state)
        peer = dict(agent=PEER, state="online", activity="sleeping", activity_ttl=45)
        self.assertEqual(wire.shared(peer), ("sleeping", 45))
        for change in [dict(state="offline"), dict(activity_ttl=0), dict(activity_ttl=46),
                       dict(activity="unknown", activity_reason="not_loaded")]:
            self.assertIsNone(wire.shared(dict(peer, **change)))

    def test_activity_is_optional_and_unknown_values_are_filtered(self):
        main = wire.sender(ME)
        row = dict(agent=ME, client="codex", generation=main["generation"],
                   activity="untrusted", activity_reason="untrusted")
        with patch.object(wire, "client", return_value=dict(bindings=[row])):
            self.assertEqual(wire.activity()["activity"][main["pin"]],
                             dict(activity="unknown", activity_reason="unknown"))
        self.fake('import json; assert sys.argv[1:] == ["status"]; print(json.dumps(dict(bindings=[])))')
        self.assertEqual(self.invoke("activity")["ok"], False)
        self.assertEqual(self.invoke("directory")["ok"], True)

    def test_only_a_rejected_activity_subcommand_disables_local_polling(self):
        self.fake('assert sys.argv[1:] == ["activity"]; sys.exit(2)')
        self.assertEqual(self.invoke("activity"), dict(ok=False, error="activity_unsupported"))
        self.fake('sys.exit(1)')
        self.assertEqual(self.invoke("activity"), dict(ok=False, error="failed"))
        self.fake('sys.exit(2)')
        self.assertEqual(self.invoke("status"), dict(ok=False, error="failed"))
        self.fake('assert sys.argv[1:] == ["activity"]; print(\'{"bindings":[]}\')')
        self.assertEqual(self.invoke("activity"), dict(ok=True, activity={}))

    def test_duplicate_contacts_preserve_routes_and_omit_conflicting_observations(self):
        local = dict(agent=ME, client="codex", project="demo", current=False, state="online")
        peer = dict(agent=PEER, state="online", activity="working", activity_ttl=30)
        remote = dict(peer, agent=TARGET)
        other = dict(peer, agent="bob/shop/qa")
        with (patch.object(wire, "client", side_effect=[
                dict(bindings=[local]),
                dict(IDENTITY, contacts=[peer, dict(peer, activity="idle"), peer, other, other]),
                dict(REMOTE, contacts=[remote, dict(remote, state="offline"), remote])]),
              patch.object(wire, "desktop_supported", return_value=True),
              patch.object(wire, "binary")):
            data = wire.directory()
        self.assertFalse(data["partial"])
        self.assertEqual(data["routes"], {self.ref: [PEER, other["agent"]]})
        self.assertEqual(data["remote"], {self.ref: [TARGET]})
        self.assertEqual(data["presence"], {PEER: "online", other["agent"]: "online"})
        self.assertEqual(data["activities"], {other["agent"]: "working"})
        self.assertEqual(set(data["validForMs"]), {other["agent"]})

    def test_directory_checks_presence_scope_lifetime_and_excludes_private_details(self):
        remote = dict(agent="alice/shop/mac", state="online", client="codex",
                      activity="working", activity_ttl=33, activity_reason="private")
        local = dict(remote, agent=ME, project="demo", current=False)
        peer = dict(agent=PEER, state="online", activity="idle", activity_ttl=30,
                    activity_reason="private")
        hidden = [dict(peer, agent=f"bob/shop/a{n}", **fields) for n, fields in enumerate([
            dict(activity_ttl=True), dict(activity_ttl=0), dict(activity_ttl=46),
            dict(state="offline"), dict(activity="private")])]
        with (patch.object(wire, "client", side_effect=[dict(bindings=[local,remote]),
                  dict(IDENTITY, contacts=[peer]+hidden), dict(REMOTE, contacts=[
                      dict(agent=TARGET, state="online", activity="waiting", activity_ttl=20)])]),
              patch.object(wire, "desktop_supported", return_value=True),
              patch.object(wire, "binary")):
            data = wire.directory()
        self.assertEqual(data["activities"], {remote["agent"]:"working", PEER:"idle", TARGET:"waiting"})
        self.assertNotIn("private", str(data))
        self.assertTrue(0 < data["validForMs"][TARGET] <= 20000)
        self.assertEqual(set(data["activities"]), set(data["validForMs"]))
        self.assertEqual(data["remote"], {self.ref:[TARGET]})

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
elif sys.argv[1:] == ["--version"]:
    print("suprowire 1.6.1")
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

    def test_directory_keeps_preferences_private_and_independent_from_routing(self):
        second = dict(IDENTITY, agent="alice/shop/review", agent_id=12, contacts=[])
        self.fake_directory(f"print({json.dumps(second)!r})")
        before = self.invoke("directory")
        wire.preferences.save_folds({"shop": False, "local/shop": True, "team/private": True})
        after = self.invoke("directory")
        self.assertEqual(after.pop("folded"), {"shop": False, "local/shop": True})
        self.assertEqual(before.pop("folded"), {})
        self.assertEqual(before, after)
        (wire.preferences.state_dir() / "folds.json").write_text("oops")
        self.assertEqual(self.invoke("directory"), dict(before, folded={}))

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
              patch.object(wire, "desktop_supported", return_value=False),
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

    def test_desktop_routes_anchored_to_main_pairing(self):
        wire.preferences.save_folds({"other/studio": True})
        key, mid = str(uuid4()), str(uuid4())
        generation = wire.sender(ME)["generation"]
        rows = [dict(agent=ME, state="online", current=False, client="codex", project="demo")]
        receipt = dict(source=ME, message=dict(sender="alice/studio/reply", recipient=TARGET, id=mid))
        report = dict(message_id=mid, recipient=TARGET, delivered_at="2026-01-02T03:04:05+00:00")
        self.fake(f"""
args = sys.argv[1:]
if args == ["status"]:
    print({json.dumps(dict(bindings=rows))!r})
elif args == ["--version"]:
    print("suprowire 1.7.0")
elif args == ["--profile", {str(self.profile)!r}, "contacts"]:
    print({json.dumps(IDENTITY)!r})
else:
    assert args[:2] == ["desktop", {generation!r}]
    if args[2:] == ["contacts"]:
        print({json.dumps(REMOTE)!r})
    elif args[2:] == ["delivery", {mid!r}]:
        print({json.dumps(report)!r})
    else:
        assert args[2:] == ["send", {TARGET!r}, "--from", {ME!r}, "--idempotency-key", {key!r}]
        assert sys.stdin.buffer.read() == b"private"
        print({json.dumps(receipt)!r})
""")
        before = self.invoke("directory")
        self.assertFalse(before["partial"])
        self.assertEqual(before["routes"], {self.ref: [PEER]})
        self.assertEqual(before["remote"], {self.ref: [TARGET]})
        self.assertEqual(before["presence"], {TARGET: "online"})
        self.assertEqual(before["folded"], {"other/studio": True})
        for secret in (generation, "https://", str(self.root)):
            self.assertNotIn(secret, str(before))
        self.assertEqual(self.invoke("send", self.ref, TARGET, key, body=b"private"),
                         {"ok": True, "id": mid})
        self.assertEqual(self.invoke("directory")["remembered"], {"studio": self.ref})
        self.assertEqual(self.invoke("delivery", self.ref, mid, TARGET), {"ok": True, "stage": "delivered"})
        self.assertFalse(self.invoke("delivery", self.ref, mid, "alice/studio/other")["ok"])

    def test_desktop_compatibility_and_closed_panel(self):
        row = dict(agent=ME, current=False, client="codex", project="demo")
        for version in (b"suprowire 1.6.1", b"suprowire 1.7.0-rc.1", b"unexpected"):
            with (patch.object(wire, "binary"), patch.object(wire, "output", return_value=version) as output,
                  patch.object(wire, "client", return_value=dict(bindings=[row])),
                  patch.object(wire, "contacts", return_value={PEER: "offline"}),
                  patch.object(wire, "remote_contacts") as remote):
                wire.status()
                output.assert_not_called()
                result = wire.directory()
                output.assert_called_once_with("--version", timeout=1)
                remote.assert_not_called()
                self.assertEqual(result["routes"], {self.ref: [PEER]})
                self.assertNotIn("remote", result)
                self.assertEqual(result["partial"], version == b"unexpected")

    def test_failed_version_probe_differs_from_old_client_and_lost_contact(self):
        row = dict(agent=ME, current=False, client="codex", project="demo")
        for value, error in [(b"suprowire 1.6.1", "version_required"), (None, "version_check")]:
            with (patch.object(wire, "binary"), patch.object(wire, "output", return_value=value,
                  side_effect=None if value else wire.WireError("timeout")),
                  patch.object(wire, "client", return_value=dict(bindings=[row])),
                  patch.object(wire, "contacts", return_value={PEER: "offline"}),
                  patch.object(wire, "remote_contacts") as remote, patch.object(sys, "stdin") as stdin):
                result = wire.directory()
                self.assertEqual(result["partial"], value is None)
                self.assertEqual(result["routes"], {self.ref: [PEER]})
                stdin.buffer = io.BytesIO(b"private")
                with self.assertRaisesRegex(wire.WireError, error):
                    wire.send(self.ref, TARGET, str(uuid4()))
                remote.assert_not_called()

    def test_desktop_send_distinguishes_preflight_refusals_from_uncertain_writes(self):
        errors = {20: "sender_unavailable", 21: "quota", 22: "read_only", 23: "permission",
                  24: "recipient", 25: "rejected", 26: "check_failed", 1: "uncertain",
                  27: "receiver_upgrade", 28: "uncertain", 0: "uncertain"}
        self.fake(f"""
if sys.argv[1:] == ['--version']:
    print("suprowire 1.7.0")
elif sys.argv[3] == 'contacts':
    print({json.dumps(REMOTE)!r} if sys.argv[1] == "desktop" else {json.dumps(IDENTITY)!r})
else:
    assert sys.argv[3] == 'send'
    print('private rejection', file=sys.stderr)
    print('malformed receipt')
    sys.exit(int(sys.argv[-1][-2:]))
""")
        for exit_code, error in errors.items():
            with self.subTest(exit=exit_code):
                key = str(uuid4())[:-2] + f"{exit_code:02d}"
                self.assertEqual(self.invoke("send", self.ref, TARGET, key, body=b"x" * 16000),
                                 {"ok": False, "error": error})
        # A plain profile command reserves no special exit codes.
        key = str(uuid4())[:-2] + "21"
        self.assertEqual(self.invoke("send", self.ref, PEER, key, body=b"private"),
                         {"ok": False, "error": "uncertain"})

    def test_hidden_contacts_report_partial_without_discarding_unknown_presence(self):
        row = dict(agent=ME, current=False, client="codex", project="demo")
        fields = dict(hidden=1, contacts=[
            dict(agent=TARGET, state="online"), dict(agent="alice/studio/second", state="unknown"),
            dict(agent="alice/studio/third"), dict(agent="alice/studio/fourth", state="<untrusted>"),
        ])
        with (patch.object(wire, "binary"), patch.object(wire, "desktop_supported", return_value=True),
              patch.object(wire, "client", side_effect=[dict(bindings=[row]), IDENTITY, REMOTE | fields])):
            result = wire.directory()
            self.assertTrue(result["partial"])
            self.assertEqual(result["remote"][self.ref], [c["agent"] for c in fields["contacts"]])
            self.assertEqual(result["presence"], {TARGET: "online"})
            self.assertNotIn("<untrusted>", str(result))

    def test_desktop_contacts_fail_closed_and_preserve_local(self):
        row = dict(agent=ME, current=False, client="codex", project="demo")
        for fields, partial in [
            (dict(contacts=[]), False),  # no grant
            (dict(agent_id=12), True),
            (dict(truncated="no"), True),
            (dict(hidden=True), True), (dict(hidden=-1), True), (dict(hidden=513), True),
            (dict(contacts=[dict(agent="bob/studio/code", state="online")]), True),
            (dict(contacts=[dict(agent="alice/shop/other", state="online")]), True),
        ]:
            with (self.subTest(fields=fields), patch.object(wire, "binary"),
                  patch.object(wire, "desktop_supported", return_value=True),
                  patch.object(wire, "client", side_effect=[dict(bindings=[row]), IDENTITY, REMOTE | fields])):
                result = wire.directory()
                self.assertEqual(result["partial"], partial)
                self.assertEqual(result["routes"], {self.ref: [PEER]})
                self.assertNotIn("remote", result)
                self.assertEqual(result["presence"], {})

    def test_desktop_conflicts_and_native_priority(self):
        self.connection.execute("INSERT INTO bindings VALUES (?,?,?,?,?,?,?,?,?,?)", (
            "alice/app/code", "claude", "app", 12, 23, str(self.profile), str(uuid4()), str(uuid4()),
            "waiting", "https://two.test",
        ))
        self.connection.commit()
        rows = [dict(agent=a, current=False, client=c, project="demo")
                for a, c in ((ME, "codex"), ("alice/app/code", "claude"))]
        native = "alice/shop/local"

        def extra(main, *, timeout):
            if main["agent"] == ME:
                return {TARGET: "online", "alice/qa": "offline"}, True, 0
            return {TARGET: "online", native: "online"}, False, 0

        with (patch.object(wire, "binary"), patch.object(wire, "desktop_supported", return_value=True),
              patch.object(wire, "client", return_value=dict(bindings=rows)),
              patch.object(wire, "contacts", side_effect=lambda m, **kw: {native: None} if m["agent"] == ME else {}),
              patch.object(wire, "remote_contacts", side_effect=extra)):
            result = wire.directory()
            self.assertTrue(result["partial"])  # truncated
            self.assertIn("studio", result["ambiguous"])
            self.assertEqual(result["remote"], {self.ref: ["alice/qa"]})
            self.assertEqual(result["presence"], {"alice/qa": "offline"})
            self.assertEqual(result["routes"][self.ref], [native])
            # A timeout must not make a conflicting remote address look unique.
            def outage(main, *, timeout):
                if main["agent"] == ME:
                    return {TARGET: "online"}, False, 0
                raise wire.WireError("timeout")
            with patch.object(wire, "remote_contacts", side_effect=outage):
                limited = wire.directory()
                self.assertTrue(limited["partial"])
                self.assertNotIn("remote", limited)
                self.assertEqual(limited["routes"][self.ref], [native])
            self.connection.execute("UPDATE bindings SET origin='https://one.test'")
            self.connection.commit()
            self.assertNotIn(native, str(wire.directory()["remote"]))

    def test_remote_send_rechecks_grant_and_organization_before_write(self):
        with (patch.object(wire, "desktop_supported", return_value=True), patch.object(sys, "stdin") as stdin,
              patch.object(wire, "client", return_value=dict(REMOTE, contacts=[])) as cli):
            for ref, target in [(ME, TARGET), (self.ref, "bob/studio/code"), (self.ref, TARGET)]:
                stdin.buffer = io.BytesIO(b"private")
                with self.assertRaisesRegex(wire.WireError, "recipient"):
                    wire.send(ref, target, str(uuid4()))
            cli.assert_called_once_with("desktop", wire.sender(ME)["generation"], "contacts", timeout=12)

            def switch(*args, **kwargs):
                self.connection.execute("INSERT INTO accounts VALUES ('studio','https://two.test')")
                self.connection.commit()
                return REMOTE

            cli.side_effect = switch
            stdin.buffer = io.BytesIO(b"private")
            with self.assertRaisesRegex(wire.WireError, "ambiguous"):
                wire.send(self.ref, TARGET, str(uuid4()))
            self.assertEqual(cli.call_count, 2)

    def test_large_ledger_withholds_remote_without_losing_local_contacts(self):
        self.connection.executemany("INSERT INTO accounts VALUES (?,?)",
                                    [(f"space{i}", "https://two.test") for i in range(wire.MAX_ROWS)])
        self.connection.commit()
        row = dict(agent=ME, current=False, client="codex", project="demo")
        with (patch.object(wire, "binary"), patch.object(wire, "client", side_effect=[dict(bindings=[row]), IDENTITY]),
              patch.object(wire, "remote_contacts") as extra):
            result = wire.directory()
            self.assertTrue(result["partial"])
            self.assertEqual(result["routes"], {self.ref: [PEER]})
            extra.assert_not_called()
            with self.assertRaisesRegex(wire.WireError, "ambiguous"):
                wire.sender(self.ref, TARGET)

    def test_remote_screenshot_and_mismatched_receipts(self):
        key, mid = str(uuid4()), str(uuid4())
        generation = wire.sender(ME)["generation"]
        for source, author in [(ME, "alice/studio/reply"), ("alice/shop/other", "alice/studio/reply"),
                               (ME, "bob/studio/reply"), (ME, ME), (ME, TARGET),
                               (ME, "alice/shop/other"), ("alice/shop/other", ME)]:
            result = dict(source=source, message=dict(sender=author, recipient=TARGET, id=mid))
            with (patch.object(wire, "desktop_supported", return_value=True), patch.object(sys, "stdin") as stdin,
                  patch("capture.screenshot_path", return_value=self.root / "image.png"),
                  patch.object(wire, "client", side_effect=[REMOTE, result]) as cli):
                stdin.buffer = io.BytesIO()
                if source == ME and author in (ME, "alice/studio/reply"):
                    self.assertEqual(wire.send(self.ref, TARGET, key, "shot"), {"id": mid})
                else:
                    with self.assertRaisesRegex(wire.WireError, "uncertain"):
                        wire.send(self.ref, TARGET, key, "shot")
                cli.assert_called_with("desktop", generation, "send", TARGET, "--from", ME,
                                       "--idempotency-key", key, "--file", str(self.root / "image.png"),
                                       body=b"", timeout=35)


if __name__ == "__main__":
    unittest.main()
