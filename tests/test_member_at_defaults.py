"""单元测试：成员变量默认 @成员 且优先成员档案昵称。"""
import unittest, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.app.template_sending_mixin import TemplateSendingMixin


class _Store:
    def __init__(self, row): self.row = row
    def get_member(self, gid, uid): return self.row
class _Dummy(TemplateSendingMixin):
    def __init__(self, row): self.store = _Store(row)


class MemberAtDefaultsTests(unittest.TestCase):
    def test_defaults_are_at_member_and_use_profile_nickname(self):
        d = _Dummy({"username": "小明"})
        out = d._inject_member_vars({"_uid": "OPENID123"}, "g1", markdown=True)
        self.assertEqual(out["@成员"], '<qqbot-at-user id="OPENID123" />')
        self.assertEqual(out["成员"], '<qqbot-at-user id="OPENID123" />')
        self.assertEqual(out["成员昵称"], '<qqbot-at-user id="OPENID123" />')
        self.assertEqual(out["user"], '<qqbot-at-user id="OPENID123" />')
        self.assertEqual(out["username"], "小明")

    def test_short_id_explicit_name_is_replaced(self):
        d = _Dummy({"username": "小明"})
        out = d._inject_member_vars({"_uid": "OPENID123", "username": "…0311F0", "user": "OPENID123"}, "g1", markdown=False)
        self.assertEqual(out["@成员"], "@小明")
        self.assertEqual(out["成员昵称"], "@小明")
        self.assertEqual(out["user"], "@小明")

    def test_no_profile_name_still_at_member(self):
        d = _Dummy({})
        out = d._inject_member_vars({"_uid": "OPENID123"}, "g1", markdown=True)
        self.assertEqual(out["成员昵称"], '<qqbot-at-user id="OPENID123" />')
        out2 = d._inject_member_vars({"_uid": "OPENID123"}, "g1", markdown=False)
        self.assertEqual(out2["成员昵称"], "@成员")


if __name__ == "__main__":
    unittest.main()
