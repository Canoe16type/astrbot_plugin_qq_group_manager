"""单元测试：成员退群群内通知与管理员提醒设置。"""
import asyncio, unittest, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.app.qq_events_mixin import QQEventsMixin


class _Store:
    def __init__(self, cfg): self.cfg = cfg
    def all_group_settings(self, gid): return dict(self.cfg)
    def get_member(self, gid, uid): return {}
    def audit(self, *a, **k): pass
    def list_admins(self, gid): return []
    def list_reminder_admins(self, gid): return [{"group_id": gid, "user_id": "OWNER123", "role": "owner", "implicit": True}]
    def get_group(self, gid): return None

class _Members:
    def __init__(self): self.calls = 0
    def mark_left(self, gid, uid): self.calls += 1; return True

class _Fake(QQEventsMixin):
    def __init__(self, cfg):
        self.store = _Store(cfg); self.members = _Members(); self._unloaded = False
        self.sent_tpl = []; self.sent_admin = []; self.allowed = True; self.suffixes = []
    def _settings(self): return {"enable_qq_event_hooks": True}
    def _is_plugin_allowed_for_platform(self, pid, umo=""): return self.allowed
    def _scope_parts(self, gid): return ("botA", "G1")
    def _ctx_log(self, *a, **k): pass
    async def _event_send_template(self, gid, platform_id, key, variables, **kw):
        self.sent_tpl.append((key, variables)); self.suffixes.append(kw.get("suffix", ""))
    async def _notify_event_admins(self, gid, platform_id, text, kind=""):
        self.sent_admin.append((kind, text)); return True


class MemberLeaveNotifyTests(unittest.TestCase):
    def test_leave_notifies_group_even_without_member_registry(self):
        fake = _Fake({"member_registry_enabled": False, "member_leave_notify": True,
                      "member_remove_notify": True, "rejoin_notify": False})
        asyncio.run(fake._qgm_on_qq_event("group_member_remove", {
            "group_openid": "G1", "member_openid": "U123456", "username": "小明"}, "botA"))
        self.assertEqual(len(fake.sent_tpl), 1)
        key, variables = fake.sent_tpl[0]
        self.assertEqual(key, "msg_member_remove_notify")
        self.assertEqual(variables["成员昵称"], "小明")
        self.assertEqual(fake.members.calls, 0)  # 成员档案关闭时不写库但照常群发
        self.assertIn('<qqbot-at-user id="OWNER123" />', fake.suffixes[0])  # 管理员提醒附加在同一条消息末尾
        self.assertEqual(fake.sent_admin, [])  # 不再单独发第二条管理员消息

    def test_leave_switch_off_does_not_send_group_message(self):
        fake = _Fake({"member_registry_enabled": True, "member_leave_notify": False,
                      "member_remove_notify": False, "rejoin_notify": False})
        asyncio.run(fake._qgm_on_qq_event("group_member_remove", {
            "group_openid": "G1", "member_openid": "U123456"}, "botA"))
        self.assertEqual(fake.sent_tpl, [])
        self.assertEqual(fake.sent_admin, [])

    def test_whitelist_disabled_blocks_leave_event(self):
        fake = _Fake({"member_leave_notify": True}); fake.allowed = False
        asyncio.run(fake._qgm_on_qq_event("group_member_remove", {
            "group_openid": "G1", "member_openid": "U1"}, "botA"))
        self.assertEqual(fake.sent_tpl, [])


if __name__ == "__main__":
    unittest.main()
