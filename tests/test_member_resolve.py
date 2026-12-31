"""单元测试：成员解析（openid/昵称/显示名）。"""
import tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from _util import ROOT
import sys
sys.path.insert(0, str(ROOT.parent))
import astrbot_plugin_qq_group_manager.main as main_mod
import astrbot_plugin_qq_group_manager.qgm2.app.runtime_mixin as _rt_mod
import astrbot_plugin_qq_group_manager.qgm2.app.message_pipeline_mixin as _rt_msg_mod
import astrbot_plugin_qq_group_manager.qgm2.app.message_ingest_mixin as _rt_ing_mod
import astrbot_plugin_qq_group_manager.qgm2.app.moderation_mixin as _rt_mod_mod
import astrbot_plugin_qq_group_manager.qgm2.app.template_sending_mixin as _rt_ts_mod
import astrbot_plugin_qq_group_manager.qgm2.app.appeal_button_mixin as _rt_ab_mod
import astrbot_plugin_qq_group_manager.qgm2.app.template_sender_mixin as _rt_tpl_mod
import astrbot_plugin_qq_group_manager.qgm2.app.qq_events_mixin as _rt_ev_mod
import astrbot_plugin_qq_group_manager.qgm2.interfaces.astrbot.web_handlers as _wh_mod
import astrbot_plugin_qq_group_manager.qgm2.app.tasks as _tasks_mod
from astrbot_plugin_qq_group_manager.qgm2.core.storage import SQLiteStore
from astrbot_plugin_qq_group_manager.qgm2.core.observability import LogBuffer
from astrbot_plugin_qq_group_manager.qgm2.core.penalties import PenaltyService
from astrbot_plugin_qq_group_manager.qgm2.core.rate_limit import MessageRateLimiter
from astrbot.api.message_components import At


class Client:
    def __init__(self): self.calls = []
    async def restrict_chat_setting(self, gid, uid, **kw): self.calls.append(("restrict", gid, uid, kw)); return {}
    async def batch_remove_members(self, gid, ids): self.calls.append(("kick", gid, tuple(ids))); return {}


class Ev:
    def __init__(self, sender="admin1", mentions=None, role="admin"):
        self.message_str = ""; self.role = role
        self.message_obj = SimpleNamespace(message=mentions or [], message_id="m", raw_message={}, self_id="bot_openid")
        self.sender = sender; self.sent = []
    def get_group_id(self): return "g1"
    def get_platform_id(self): return ""
    def get_sender_id(self): return self.sender
    def get_sender_name(self): return "Admin"
    def plain_result(self, text): return "PLAIN:" + str(text)
    async def send(self, chain): self.sent.append(chain)


class MemberResolveTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.context = None; self.obj.data_dir = self.root; self.obj.config = {}
        self.obj._panel_last = {}; self.obj.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.obj.store.init()
        self.obj.store.ensure_group("g1")
        self.obj.store.upsert_member_seen("g1", "openid_111_long", "111", "111")
        self.obj.store.upsert_member_seen("g1", "openid_222_long", "222", "小明")
        self.obj.log_buffer = LogBuffer(100); self.obj._traffic = {}; self.obj.penalties = PenaltyService(self.obj.store)
        self.obj.rate_limiter = MessageRateLimiter(passive_max=50, active_per_minute=50)
        self.client = Client(); self.obj._qq_client_for_event = lambda ev: self.client; self.obj._qq_client_for_group = lambda gid: self.client

    async def asyncTearDown(self):
        self.tmp.cleanup()

    def test_resolve_qqofficial_at_openid_name_and_markup(self):
        ev = Ev(mentions=[At(qq="bot_openid", name="小16"), At(qq="openid_111_long", name="111")])
        self.assertEqual(self.obj._extract_mentions(ev), [{"id": "openid_111_long", "name": "111"}])
        self.assertEqual(self.obj._resolve_member(ev, "g1", "@111")[0], "openid_111_long")
        self.assertEqual(self.obj._resolve_member(ev, "g1", "<@!openid_111_long>")[0], "openid_111_long")
        self.assertEqual(self.obj._resolve_member(ev, "g1", "")[0], "openid_111_long")
        self.assertEqual(self.obj._resolve_member(ev, "g1", "小明")[0], "openid_222_long")
        oid, err = self.obj._resolve_member(ev, "g1", "不存在")
        self.assertFalse(oid); self.assertIn("未找到", err)

    async def test_revoke_by_at_member_name_picks_latest_active_mute(self):
        p1 = self.obj.penalties.record("g1", "openid_111_long", "mute", reason="10min")
        p2 = self.obj.penalties.record("g1", "openid_111_long", "mute", reason="20min")
        ev = Ev(mentions=[At(qq="openid_111_long", name="111")])
        _ = [x async for x in self.obj._impl_cmd_revoke_penalty(ev, "@111", "测试")]
        self.assertTrue(any(c[0] == "restrict" and c[2] == "openid_111_long" and c[3].get("op") == "del" for c in self.client.calls), self.client.calls)
        self.assertEqual(self.obj.store.get_penalty(p2)["status"], "revoked")
        self.assertEqual(self.obj.store.get_penalty(p1)["status"], "active")
        # second active mute (p1) is normally revoked next, then no active left
        ev2 = Ev(mentions=[At(qq="openid_111_long", name="111")])
        _ = [x async for x in self.obj._impl_cmd_revoke_penalty(ev2, "@111")]
        self.assertEqual(self.obj.store.get_penalty(p1)["status"], "revoked")
        ev3 = Ev(mentions=[At(qq="openid_111_long", name="111")])
        out = [x async for x in self.obj._impl_cmd_revoke_penalty(ev3, "@111")]
        self.assertIn("没有生效中的禁言", str(out))
        # nickname path with no mentions
        self.obj.penalties.record("g1", "openid_222_long", "mute", reason="x")
        ev3 = Ev()
        _ = [x async for x in self.obj._impl_cmd_revoke_penalty(ev3, "@小明")]
        self.assertTrue(any(c[0] == "restrict" and c[2] == "openid_222_long" for c in self.client.calls))

    async def test_mute_and_members_accept_at_component(self):
        ev = Ev(mentions=[At(qq="openid_111_long", name="111")])
        _ = [x async for x in self.obj._impl_cmd_mute(ev, "", 5)]
        self.assertTrue(any(c[0] == "restrict" and c[2] == "openid_111_long" and str(c[3].get("op")) == "add" for c in self.client.calls), self.client.calls)
        ev2 = Ev(mentions=[At(qq="openid_222_long", name="小明")])
        out = [x async for x in self.obj._impl_cmd_members(ev2, "查", "")]
        self.assertTrue(any("openid_222_long" in str(x) for x in out), out)


if __name__ == "__main__":
    unittest.main()
