import tempfile
import unittest
from pathlib import Path

from qgm.features.status import group_state


class GroupStateTest(unittest.TestCase):
    def test_known_groups_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "known_groups.json")
            group_state.save_known_groups(path, {"g": "bot"})
            self.assertEqual(group_state.load_known_groups(path), {"g": "bot"})

    def test_intro_roundtrip_and_bad_pending(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "intro.json")
            Path(path).write_text('{"done":{"g":"event"},"pending":{"bad":"x","ok":1}}', encoding="utf-8")
            done, pending = group_state.load_intro_state(path)
            self.assertEqual(done, {"g": "event"})
            self.assertEqual(pending, {"ok": 1.0})


if __name__ == "__main__":
    unittest.main()
