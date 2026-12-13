import os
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
