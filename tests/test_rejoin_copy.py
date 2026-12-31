"""单元测试：多次进/退群专用文案开关 rejoin_copy。"""
import asyncio, unittest, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.app.qq_events_mixin import QQEventsMixin


class _Store:
    def __init__(self, cfg, member=None): self.cfg = cfg; self.member = member or {}
    def all_group_settings(self, gid): return dict(self.cfg)
    def get_member(self, gid, uid): return dict(self.member)
    def audit(self, *a, **k): pass
    def list_reminder_admins(self, gid): return []
    def get_group(self, gid): return None
    def ensure_group(self, gid, **kw): pass

class _Members:
    def __init__(self, uid): self.uid = uid
    def mark_left(self, gid, uid): return True
    def mark_join(self, gid, uid, **kw): return True
    def observe(self, *args, **kw): return {"username": kw.get("username", "小明"), "join_count": 1, "leave_count": 1, "status": "left"}

class _Fake(QQEventsMixin):
    def __init__(self, cfg, member=None, uid="U1"):
        self.store = _Store(cfg, member); self.members = _Members(uid); self._unloaded = False
        self.sent = []
    def _settings(self): return {"enable_qq_event_hooks": True}
    def _is_plugin_allowed_for_platform(self, pid, umo=""): return True
    def _scope_parts(self, gid): return ("botA", "G1")
    def _ctx_log(self, *a, **k): pass
    async def _event_send_template(self, gid, platform_id, key, variables, **kw):
        self.sent.append((key, variables, kw.get("suffix", "")))


class RejoinCopyTests(unittest.TestCase):
    def test_leave_multi_uses_special_template_only_when_enabled(self):
        base_cfg = {"member_registry_enabled": True, "member_leave_notify": True, "member_remove_notify": False}
        member = {"username": "小明", "leave_count": 2}
        fake_on = _Fake({**base_cfg, "rejoin_copy": True}, member)
        asyncio.run(fake_on._qgm_on_qq_event("group_member_remove", {"group_openid": "G1", "member_openid": "U1"}, "botA"))
        self.assertEqual(fake_on.sent[0][0], "msg_member_leave_rejoin")
        fake_off = _Fake({**base_cfg, "rejoin_copy": False}, member)
        asyncio.run(fake_off._qgm_on_qq_event("group_member_remove", {"group_openid": "G1", "member_openid": "U1"}, "botA"))
        self.assertEqual(fake_off.sent[0][0], "msg_member_remove_notify")

    def test_rejoin_welcome_special_template_only_when_enabled(self):
        base_cfg = {"member_registry_enabled": True, "welcome_enabled": True, "rejoin_notify": False}
        member = {"status": "left", "join_count": 1, "leave_count": 1, "username": "小明"}
        fake_on = _Fake({**base_cfg, "rejoin_copy": True}, member)
        asyncio.run(fake_on._qgm_on_qq_event("group_member_add", {"group_openid": "G1", "member_openid": "U1", "username": "小明"}, "botA"))
        self.assertEqual(fake_on.sent[0][0], "msg_welcome_rejoin")
        fake_off = _Fake({**base_cfg, "rejoin_copy": False}, member)
        asyncio.run(fake_off._qgm_on_qq_event("group_member_add", {"group_openid": "G1", "member_openid": "U1", "username": "小明"}, "botA"))
        self.assertEqual(fake_off.sent[0][0], "msg_welcome_after_approve")


if __name__ == "__main__":
    unittest.main()
