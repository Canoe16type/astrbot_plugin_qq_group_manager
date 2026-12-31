"""单元测试：处罚成员展示名优先成员档案昵称。"""
import unittest, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.core.common import member_display_name


class PenaltyMemberDisplayTests(unittest.TestCase):
    def test_prefer_profile_nickname_then_full_openid(self):
        self.assertEqual(member_display_name({"username": "小明", "group_nickname": "群名片"}, "OPENID123"), "小明")
        self.assertEqual(member_display_name({"username": "", "group_nickname": "群名片"}, "OPENID123"), "群名片")
        self.assertEqual(member_display_name({}, "OPENID1234567890"), "OPENID1234567890")
        self.assertEqual(member_display_name(None, "OPENID1234567890"), "OPENID1234567890")


if __name__ == "__main__":
    unittest.main()
