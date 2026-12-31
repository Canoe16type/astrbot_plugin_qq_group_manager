"""单元测试：permissions 相关测试。"""
import unittest
from _util import QGM2
from core.permissions import is_admin


class E:
    def __init__(self, sid, role=""): self.sid=sid; self.role=role; self.message_obj=None
    def get_sender_id(self): return self.sid


class PermTests(unittest.TestCase):
    def test_extra_and_roles(self):
        s = {"admin_openids": ["u1"], "admin_use_astrbot_admin": False, "admin_use_qq_role": False}
        self.assertTrue(is_admin(E("u1"), s)); self.assertFalse(is_admin(E("u2"), s))
        s2 = {"admin_use_astrbot_admin": False, "admin_use_qq_role": True}
        class Ev(E): pass
        e = Ev("u2"); e.message_obj = type("M", (), {"raw_message": {"author": {"member_role": "admin"}}})()
        self.assertTrue(is_admin(e, s2))


if __name__ == "__main__":
    unittest.main()
