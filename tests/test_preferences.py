import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import preferences


class PreferencesTest(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=root))

    def test_namespace_and_pairing_boundaries(self):
        original = "alice/shop/code@original"
        self.assertFalse(preferences.matches("shop", original))
        preferences.remember("shop", original)
        self.assertTrue(preferences.matches("shop", original))
        self.assertFalse(preferences.matches("shop", "alice/shop/code@replaced"))
        self.assertFalse(preferences.matches("studio", original))
        path = preferences.location("shop")
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.assertNotIn("alice", path.read_text())
        self.assertNotIn("shop", path.name)
        preferences.remember("shop", "alice/shop/review@paired")
        self.assertFalse(preferences.matches("shop", original))

    def test_non_private_or_unwritable_location_does_not_affect_delivery(self):
        folder = preferences.location("shop").parent
        folder.mkdir(mode=0o755)
        folder.chmod(0o755)
        preferences.remember("shop", "ref")
        self.assertEqual(list(folder.iterdir()), [])
        folder.rmdir()
        folder.touch()
        preferences.remember("shop", "ref")
        self.assertFalse(preferences.matches("shop", "ref"))

    def save(self, data):
        response = subprocess.run(
            [sys.executable, "-B", preferences.__file__, "save"],
            input=data if isinstance(data, bytes) else json.dumps(data).encode(),
            capture_output=True, check=True, timeout=5,
        )
        self.assertEqual(response.stderr, b"")
        return json.loads(response.stdout)

    def test_fold_round_trip_and_privacy(self):
        self.assertEqual(preferences.load_folds({"shop"}), {})
        selected = {"shop": False, "local/shop": True, "other/shop": False,
                    "team/shop": True, "automatic/shop": False}
        self.assertEqual(self.save(selected), {"ok": True})
        path = preferences.state_dir() / "folds.json"
        self.assertEqual(path.parent.stat().st_mode & 0o077, 0)
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.assertNotIn("shop", path.read_text())
        self.assertEqual(self.save({"local/shop": False, "studio": True}), {"ok": True})
        selected["local/shop"] = False
        self.assertEqual(preferences.load_folds({"shop", "absent"}), selected)
        namespaces = [f"space{i}" for i in range(600)] + ["studio"]
        self.assertEqual(preferences.load_folds(iter(namespaces)), {"studio": True})

    def test_invalid_folds_leave_saved_preferences_intact(self):
        preferences.save_folds({"shop": True})
        for invalid in [[], {"shop": 1}, {"shop": None}, {"team/shop/alice": True},
                        {"alice/shop": True}, {"other/": False}, {"a" * 33: True},
                        {"../shop": False}, b"oops", b" " * preferences.MAX_BYTES + b"{}"]:
            with self.subTest(payload=type(invalid)):
                self.assertEqual(self.save(invalid), {"ok": False})
        self.assertEqual(preferences.load_folds(["team/shop"]), {})
        self.assertEqual(preferences.load_folds(["shop"]), {"shop": True})

    def test_non_private_folds_are_not_used(self):
        folder = preferences.state_dir()
        folder.mkdir(mode=0o700)
        path = folder / "folds.json"
        path.symlink_to(folder / "other")
        self.assertEqual(preferences.load_folds(["shop"]), {})
        self.assertEqual(self.save({"shop": True}), {"ok": False})
        self.assertTrue(path.is_symlink())
        path.unlink()
        folder.chmod(0o755)
        self.assertEqual(self.save({"shop": True}), {"ok": False})
        self.assertEqual(list(folder.iterdir()), [])

    def test_bad_saved_folds_never_reach_the_widget(self):
        preferences.save_folds({"shop": True})
        path = preferences.state_dir() / "folds.json"
        for payload in [b"oops", b'{"shop":true}', b" " * preferences.MAX_BYTES + b"{}",
                        json.dumps({preferences.fingerprint("shop"): 1}).encode()]:
            path.write_bytes(payload)
            self.assertEqual(preferences.load_folds(["shop"]), {})

    def test_only_the_most_recent_choices_are_kept(self):
        with patch.object(preferences, "MAX_FOLDS", 2):
            preferences.save_folds({"shop": True, "team/shop": True})
            preferences.save_folds({"shop": False, "lab": True})
            self.assertEqual(preferences.load_folds(["shop", "lab"]), {"shop": False, "lab": True})

    def test_failed_replace_preserves_previous_folds(self):
        preferences.save_folds({"shop": True})
        with patch("preferences.Path.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                preferences.save_folds({"shop": False})
        self.assertEqual(preferences.load_folds(["shop"]), {"shop": True})
        self.assertEqual([p.name for p in preferences.state_dir().iterdir()], ["folds.json"])
