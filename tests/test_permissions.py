import unittest
from types import SimpleNamespace

from qgm.features import permissions


class _Log:
    def debug(self, *a):
        pass
    def warning(self, *a):
        pass


class _Host:
    def __init__(self, cfg, role="member", admins=None):
        self.cfg = cfg
        self.context = SimpleNamespace(get_config=lambda: {"admins_id": admins or []})
        self.logger = _Log()
        self._qq_group_admins = {"g": {"u1"}}

    def _read_config_value(self, path, default=None, legacy_keys=()):
        return self.cfg.get(path[-1], default)

    def _get_qq_role(self, event):
        return self.role


class PermissionsTest(unittest.TestCase):
    def test_is_admin_any(self):
        h = _Host({"admin_use_astrbot_admin": True, "admin_use_qq_role": False, "admin_mode": "any"}, admins=["u1"])
        self.assertTrue(permissions.is_admin(h, SimpleNamespace(get_sender_id=lambda: "u1", role="member")))
        self.assertFalse(permissions.is_admin(h, SimpleNamespace(get_sender_id=lambda: "u2", role="member")))

    def test_get_qq_role(self):
        event = SimpleNamespace(message_obj=SimpleNamespace(raw_message=SimpleNamespace(author=SimpleNamespace(member_role="owner"))))
        self.assertEqual(permissions.get_qq_role(event), "owner")

    def test_bot_admin_and_qq_admin(self):
        h = _Host({"admin_use_astrbot_admin": True, "admin_openids": ["u9"]}, admins=[])
        self.assertTrue(permissions.is_bot_admin_only(h, SimpleNamespace(get_sender_id=lambda: "u9", role="member")))
        self.assertTrue(permissions.is_qq_admin_openid(h, "g", "u1"))


if __name__ == "__main__":
    unittest.main()
