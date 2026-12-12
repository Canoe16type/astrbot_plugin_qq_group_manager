"""成员多次进/退群文案的按群偏好。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent))

from plugins.astrbot_plugin_qq_group_manager.qgm.features.members import group_prefs


class _Host:
    def __init__(self, root):
        self.root = root

    def _plugin_data_dir(self):
        return self.root


class GroupPrefsTest(unittest.TestCase):
    def test_default_on_and_per_group_off(self):
        with tempfile.TemporaryDirectory() as d:
            h = _Host(d)
            self.assertTrue(group_prefs.rejoin_copy(h, "g1"))
            group_prefs.set_rejoin_copy(h, "g1", False)
            self.assertFalse(group_prefs.rejoin_copy(h, "g1"))
            self.assertTrue(group_prefs.rejoin_copy(h, "g2"))
            # 重新读取仍是关闭
            self.assertFalse(group_prefs.rejoin_copy(h, "g1"))


if __name__ == "__main__":
    unittest.main()
