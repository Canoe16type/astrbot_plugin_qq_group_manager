"""单元测试：remaining gaps 相关测试。"""
import json, tempfile, unittest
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
from astrbot_plugin_qq_group_manager.qgm2.core.variant import VariantMatcher
from astrbot_plugin_qq_group_manager.qgm2.core.pipeline import ModerationPipeline
from astrbot_plugin_qq_group_manager.qgm2.core.moderation import ModerationEngine
from astrbot_plugin_qq_group_manager.qgm2.core.evidence import EvidenceService
from astrbot_plugin_qq_group_manager.qgm2.core.penalties import PenaltyService
from astrbot_plugin_qq_group_manager.qgm2.core.observability import LogBuffer
from astrbot_plugin_qq_group_manager.qgm2.core.rate_limit import MessageRateLimiter
from astrbot_plugin_qq_group_manager.qgm2.adapters.astrbot.events import InboundMessage


class FakeReq:
    def __init__(self, query=None, payload=None):
        self.query = query or {}; self.payload = payload or {}; self.method = "POST"
    async def json(self, default=None): return self.payload


class FakeEvent:
    def __init__(self, sender="u1", message=None, message_id="evt1"):
        self.message_str = ""; self.role = "member"
        self.message_obj = SimpleNamespace(message=message or [], message_id=message_id, raw_message={})
        self.sender = sender; self.sent = []
    def get_group_id(self): return "g1"
    def get_platform_id(self): return ""
    def get_sender_id(self): return self.sender
    def get_sender_name(self): return "测试用户"
    def plain_result(self, text): return "PLAIN:" + str(text)
    async def send(self, chain): self.sent.append(chain)
    def all_text(self):
        out = []
        for ch in self.sent:
            for c in getattr(ch, "chain", []) or []:
                if getattr(c, "text", None): out.append(str(c.text))
        return "\n".join(out)


class FakeClient:
    def __init__(self): self.calls = []
    async def delete_message(self, gid, mid): self.calls.append(("delete", gid, mid)); return {}
    async def restrict_chat_setting(self, gid, uid, **kw): self.calls.append(("mute", gid, uid, kw)); return {}
    async def send_group_message(self, gid, text, **kw): self.calls.append(("send", gid, text, kw)); return {}


class RemainingGapsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.context = None; self.obj.data_dir = self.root; self.obj.config = {}
        self.obj._panel_last = {}
        self.obj.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.obj.store.init()
        self.obj.store.ensure_group("g1", platform_id="")
        self.obj.log_buffer = LogBuffer(500); self.obj._traffic = {}
        self.obj.rate_limiter = MessageRateLimiter(passive_max=50, active_per_minute=50)
        self.obj.moderation = ModerationEngine()
        self.obj.pipeline = ModerationPipeline(self.obj.store, self.obj.moderation, None)
        from astrbot_plugin_qq_group_manager.qgm2.core.lexicon import LexiconService
        from astrbot_plugin_qq_group_manager.qgm2.core.rules import RulesService
        self.obj.lexicons = LexiconService(self.obj.store)
        self.obj.rules = RulesService(self.obj.store)
        self.obj.penalties = PenaltyService(self.obj.store)
        self.obj.evidence = EvidenceService(self.obj.store, self.root)
        self.obj._recent_msgs = {}; self.obj._report_guard = {}; self.obj._report_pending = set()
        self.obj.appeals = None; self.obj.day_log = None

    async def asyncTearDown(self):
        self.tmp.cleanup()

    def set_req(self, payload=None, query=None):
        main_mod.request = FakeReq(query, payload)
        try:
            _rt_mod.request = main_mod.request
            try: _rt_msg_mod.request = _rt_mod.request
            except Exception: pass
            try: _rt_ing_mod.request = _rt_mod.request
            except Exception: pass
            try: _rt_mod_mod.request = _rt_mod.request
            except Exception: pass
            try: _rt_tpl_mod.request = _rt_mod.request
            except Exception: pass
            try: _rt_ts_mod.request = _rt_mod.request
            except Exception: pass
            try: _rt_ab_mod.request = _rt_mod.request
            except Exception: pass
            try: _rt_ev_mod.request = _rt_mod.request
            except Exception: pass
        except Exception:
            pass

    async def test_variant_matcher_channels(self):
        vm = VariantMatcher.shared()
        words = ["加微信", "代开发票", "傻逼"]
        self.assertTrue(any(h["method"] == "separator" for h in vm.scan("加·微·信", words)))
        self.assertTrue(any(h["method"] == "pinyin" for h in vm.scan("加威信", words)))
        self.assertTrue(any(h["method"] in {"confusable", "pinyin"} for h in vm.scan("代开發票", words)))
        self.assertTrue(any(h["method"] == "abbr" for h in vm.scan("jwx 走起", words)))
        self.assertEqual(vm.scan("今天天气不错", words), [])

    async def test_pipeline_variant_keyword_enhancement(self):
        self.obj.store.set_group_setting("g1", "enable_keyword", True)
        self.obj.store.set_group_setting("g1", "enable_model", False)
        self.obj.store.set_group_setting("g1", "variant_enabled", True)
        res = self.obj.pipeline.handle_text("g1", "u1", "加·微·信", "u", ["加微信"], force=True)
        self.assertEqual(res["result"], "violation")
        self.assertEqual(res["source"], "keyword_variant")
        self.assertEqual(res["severity"], "low")
        # off -> normal
        self.obj.store.set_group_setting("g1", "variant_enabled", False)
        res2 = self.obj.pipeline.handle_text("g1", "u1", "加·微·信2", "u", ["加微信"], force=True)
        self.assertEqual(res2["result"], "normal")

    async def test_quoted_voice_only_report_uses_stt(self):
        self.obj.store.set_group_setting("g1", "enable_keyword", True)
        self.obj.store.set_group_setting("g1", "keywords", ["违规词"])
        self.obj.store.set_group_setting("g1", "enable_voice_text", True)
        self.obj.store.set_group_setting("g1", "report_ack_enabled", False)
        async def fake_stt(url): return "这是违规词语音"
        self.obj._stt_transcribe = fake_stt
        from astrbot.api.message_components import Reply, Record
        self.obj._remember_recent(InboundMessage(group_id="g1", user_id="u9", username="Bob", text="", message_id="m9"))
        ev = FakeEvent(message=[Reply(id="REFIDX_9", message_str="", chain=[Record(file="http://example.com/a.amr")])])
        out = [x async for x in self.obj._impl_cmd_report(ev)]
        rows = self.obj.store.recent_verdicts("g1", 5)
        self.assertTrue(rows and rows[-1]["result"] == "violation", out)

    async def test_report_image_evidence_saved(self):
        png = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000a49444154789c6300010000050001")
        async def fake_dl(url, max_bytes=0, **kw): return png, "image/png"
        orig = main_mod.download_media
        main_mod.download_media = fake_dl
        try:
            _rt_mod.download_media = main_mod.download_media
            try: _rt_msg_mod.download_media = _rt_mod.download_media
            except Exception: pass
            try: _rt_ing_mod.download_media = _rt_mod.download_media
            except Exception: pass
            try: _rt_mod_mod.download_media = _rt_mod.download_media
            except Exception: pass
            try: _rt_tpl_mod.download_media = _rt_mod.download_media
            except Exception: pass
            try: _rt_ts_mod.download_media = _rt_mod.download_media
            except Exception: pass
            try: _rt_ab_mod.download_media = _rt_mod.download_media
            except Exception: pass
            try: _rt_ev_mod.download_media = _rt_mod.download_media
            except Exception: pass
        except Exception:
            pass
        _wh_mod.download_media = main_mod.download_media
        try:
            n = await self.obj._save_report_evidence("g1", ["http://example.com/x.png"], 7)
        finally:
            main_mod.download_media = orig
            try:
                _rt_mod.download_media = main_mod.download_media
                try: _rt_msg_mod.download_media = _rt_mod.download_media
                except Exception: pass
                try: _rt_ing_mod.download_media = _rt_mod.download_media
                except Exception: pass
                try: _rt_mod_mod.download_media = _rt_mod.download_media
                except Exception: pass
                try: _rt_tpl_mod.download_media = _rt_mod.download_media
                except Exception: pass
                try: _rt_ts_mod.download_media = _rt_mod.download_media
                except Exception: pass
                try: _rt_ab_mod.download_media = _rt_mod.download_media
                except Exception: pass
                try: _rt_ev_mod.download_media = _rt_mod.download_media
                except Exception: pass
            except Exception:
                pass
            _wh_mod.download_media = main_mod.download_media
        self.assertEqual(n, 1)
        stats = self.obj.store.evidence_stats()
        self.assertGreaterEqual(int(stats.get("count") or stats.get("total") or stats.get("files") or 0), 1)

    async def test_todo_list_and_resolve(self):
        vid = self.obj.store.record_verdict("g1", "violation", user_id="u9", source="report:model",
                                            matched=[], reason="低置信度", action="pending_review",
                                            content_text="bad", msg_id="m9", reporter="u1", severity="high")
        self.set_req(query={"group_id": "g1"})
        r = json.loads((await self.obj.web_todo_list()).body.decode())
        self.assertTrue(r["ok"]); self.assertEqual(r["items"][0]["id"], vid)
        client = FakeClient()
        self.obj._qq_client_for_group = lambda gid: client
        self.set_req({"id": vid, "action": "recall_mute", "minutes": 5, "confirm": True})
        r2 = json.loads((await self.obj.web_todo_resolve()).body.decode())
        self.assertTrue(r2["ok"], r2)
        self.assertTrue(any(c[0] == "delete" and c[2] == "m9" for c in client.calls), client.calls)
        self.assertTrue(any(c[0] == "mute" and c[2] == "u9" for c in client.calls), client.calls)
        row = self.obj.store.get_verdict(vid)
        self.assertEqual(row["executed"], 1); self.assertEqual(row["action"], "recall_mute")
        self.assertEqual(row["ban_seconds"], 300)
        # gone from pending list; dismiss another
        vid2 = self.obj.store.record_verdict("g1", "violation", user_id="u8", source="report:model",
                                             matched=[], reason="x", action="pending_review", content_text="y")
        self.set_req({"id": vid2, "action": "dismiss", "confirm": True})
        r3 = json.loads((await self.obj.web_todo_resolve()).body.decode())
        self.assertTrue(r3["ok"], r3)
        self.set_req(query={"group_id": "g1"})
        r4 = json.loads((await self.obj.web_todo_list()).body.decode())
        self.assertEqual(r4["items"], [])


    async def test_appeal_prompt_has_real_button_and_button_creates_appeal(self):
        from astrbot_plugin_qq_group_manager.qgm2.core.appeals import AppealService
        self.obj.appeals = AppealService(self.obj.store)
        self.obj.store.set_group_setting("g1", "appeal_enabled", True)
        vid = self.obj.store.record_verdict("g1", "violation", user_id="u9", source="report:model",
                                            matched=[], reason="x", action="notice", content_text="bad")
        client = FakeClient()
        self.obj._qq_client_for_event = lambda ev: client
        self.obj._qq_client_for_group = lambda gid: client
        ev = FakeEvent(message=[], sender="u1")
        ok = await self.obj._send_appeal_prompt(ev, "g1", vid, {"user": "u9", "reason": "x"})
        self.assertTrue(ok)
        sends = [c for c in client.calls if c[0] == "send"]
        self.assertTrue(sends)
        kb = sends[-1][3].get("keyboard")
        self.assertIsNotNone(kb)
        row = kb["content"]["rows"][0]
        self.assertIn("buttons", row)
        self.assertEqual(len(row["buttons"]), 2)
        self.assertEqual(row["buttons"][0]["render_data"]["label"], "审核机制复核")
        self.assertEqual(row["buttons"][1]["render_data"]["label"], "@管理员复核")
        self.assertIn("qgm2:appeal:ai:", row["buttons"][0]["action"]["data"])
        self.assertIn("qgm2:appeal:admin:", row["buttons"][1]["action"]["data"])
        # admin button: creates pending appeal and @mentions registered admin
        self.obj.store.add_admin("g1", "u_admin", "admin")
        class BtnEvent(FakeEvent):
            def __init__(self, aid, sender="u9"):
                super().__init__(message=[], sender=sender); self._aid = aid
            def get_button_interaction(self):
                return SimpleNamespace(action_id=self._aid, data=None)
        bev = BtnEvent(f"qgm2:appeal:admin:{vid}")
        _ = [x async for x in self.obj.on_qgm2_button(bev)]
        rows = self.obj.store.list_appeals("g1", "pending")
        self.assertEqual(len(rows), 1); self.assertEqual(int(rows[0]["verdict_id"]), vid)
        self.assertTrue(any(c[0] == "send" and '<qqbot-at-user id="u_admin" />' in str(c[2]) for c in client.calls), client.calls)
        # AI button: mock second review -> overturn accepted automatically
        vid2 = self.obj.store.record_verdict("g1", "violation", user_id="u9", source="report:model",
                                             matched=[], reason="误判", action="notice", content_text="正常话")
        async def fake_ai(gid, verdict, cfg):
            return {"ok": True, "overturn": True, "reason": "原判定证据不足", "confidence": 0.96, "model": "m1", "total_tokens": 10}
        self.obj._ai_appeal_review = fake_ai
        bev2 = BtnEvent(f"qgm2:appeal:ai:{vid2}")
        _ = [x async for x in self.obj.on_qgm2_button(bev2)]
        all_appeals = self.obj.store.list_appeals("g1", "")
        ai_ap = [a for a in all_appeals if int(a.get("verdict_id") or 0) == vid2]
        self.assertEqual(len(ai_ap), 1); self.assertEqual(ai_ap[0]["status"], "resolved"); self.assertEqual(ai_ap[0]["result"], "accepted")
    async def test_help_command_uses_page_template_override(self):
        img = {"source": "url", "url": "", "path": "", "html": "", "width": 0, "height": 0}
        self.obj.store.set_template("group", "msg_help", "markdown", "### 自定义帮助 {user}", img, group_id="g1")
        ev = FakeEvent()
        out = [x async for x in self.obj.cmd_help(ev)]
        text = ev.all_text()
        self.assertIn("自定义帮助", text)
        self.assertNotIn("【审核】", text)

    async def test_on_group_message_remembers_recent_and_whitelist(self):
        self.obj.store.set_group_setting("g1", "audit_enabled", True)
        self.obj.store.set_group_setting("g1", "dry_run", True)
        self.obj.store.set_group_setting("g1", "enable_keyword", True)
        self.obj.store.set_group_setting("g1", "keywords", ["bad"])
        self.obj.store.set_group_setting("g1", "whitelist", ["u_white"])
        ev = FakeEvent(sender="u_white", message=[], message_id="m_white")
        ev.message_str = "bad"
        await self.obj.on_group_message(ev)
        self.assertTrue(any(r.get("id") == "m_white" for r in (self.obj._recent_msgs.get("g1") or [])))
        self.assertEqual(self.obj.store.count_user_violations("g1", "u_white"), 0)
        ev2 = FakeEvent(sender="u2", message=[], message_id="m_bad")
        ev2.message_str = "bad"
        await self.obj.on_group_message(ev2)
        rows = self.obj.store.recent_verdicts("g1", 10)
        self.assertTrue(rows and rows[-1]["user_id"] == "u2", rows)
        self.assertEqual(rows[-1]["msg_id"], "m_bad")
        daily = self.obj.stats.daily_stats(7) if hasattr(self.obj, "stats") else []
        # on_group_message 必须产生日流量埋点
        with self.obj.store._connect() as _c:
            tr = _c.execute("SELECT COALESCE(SUM(messages),0) FROM daily_traffic WHERE group_id='g1'").fetchone()[0]
        self.assertGreaterEqual(int(tr), 2)


if __name__ == "__main__":
    unittest.main()


class OfficialMentionAndAvatarTests(unittest.TestCase):
    def test_format_at_uses_official_markdown_tag_and_plain_fallback(self):
        from astrbot_plugin_qq_group_manager.main import _format_at
        self.assertEqual(_format_at("U123", "测试用户", True), '<qqbot-at-user id="U123" />')
        self.assertEqual(_format_at("U123", "测试用户", False), "@测试用户")

    def test_keyboard_group_id_fits_qq_limit(self):
        from astrbot_plugin_qq_group_manager.qgm2.core.buttons import build_join_keyboard
        kb = build_join_keyboard([{"member_openid": "U1", "username": "A", "apply_at": "1"}])
        row = kb["content"]["rows"][0]["buttons"]
        self.assertEqual(row[0]["group_id"], row[1]["group_id"])
        self.assertLessEqual(len(row[0]["group_id"]), 16)

    def test_member_avatar_storage_and_profile_update(self):
        import tempfile
        from pathlib import Path
        from astrbot_plugin_qq_group_manager.qgm2.core.members import MemberService
        from astrbot_plugin_qq_group_manager.qgm2.core.storage import SQLiteStore
        with tempfile.TemporaryDirectory() as td:
            s = SQLiteStore(Path(td) / "avatar.db"); s.init()
            svc = MemberService(s)
            svc.seen("g", "u", "Alice", "Alice群名片", "https://avatar/a.png")
            row = s.get_member("g", "u")
            self.assertEqual(row["avatar"], "https://avatar/a.png")
            s.update_member_profile("g", "u2", "Bob", "Bob群名片", "https://avatar/b.png")
            self.assertEqual(s.get_member("g", "u2")["avatar"], "https://avatar/b.png")
            self.assertEqual(s.get_member("g", "u2")["join_count"], 1)
            self.assertEqual(s.get_member("g", "u")["avatar"], "https://avatar/a.png")


class PlatformWhitelistTests(unittest.TestCase):
    def test_platform_plugin_set_filter(self):
        import types
        from astrbot_plugin_qq_group_manager.main import PLUGIN_NAME, QQGroupManagerPlugin
        class Ctx:
            def __init__(self, cfg): self.cfg = cfg
            def get_config(self, umo=None): return self.cfg
        def chk(cfg):
            obj = types.SimpleNamespace(context=Ctx(cfg))
            return QQGroupManagerPlugin._is_plugin_enabled_for_platform(obj, "平台实例A")
        self.assertFalse(chk({"plugin_set": ["other_plugin"], "disabled_plugins": []}))
        self.assertTrue(chk({"plugin_set": ["*"], "disabled_plugins": []}))
        self.assertTrue(chk({"plugin_set": [PLUGIN_NAME], "disabled_plugins": []}))
        self.assertFalse(chk({"plugin_set": [PLUGIN_NAME], "disabled_plugins": [PLUGIN_NAME]}))
        self.assertFalse(chk({"plugin_set": [], "disabled_plugins": []}))


class PlatformTypeRestrictionTests(unittest.TestCase):
    def test_only_qq_official_platform_allowed(self):
        import types
        from astrbot_plugin_qq_group_manager.main import QQGroupManagerPlugin
        class QQP:
            def meta(self): return types.SimpleNamespace(id="qq1", name="qq_official")
        class TGP:
            def meta(self): return types.SimpleNamespace(id="tg1", name="telegram")
        class PM:
            def get_insts(self): return [QQP(), TGP()]
        class Ctx:
            platform_manager = PM()
            def get_config(self, umo=None): return {"plugin_set": ["*"], "disabled_plugins": []}
        obj = types.SimpleNamespace(context=Ctx())
        obj._is_plugin_enabled_for_platform = lambda pid: QQGroupManagerPlugin._is_plugin_enabled_for_platform(obj, pid)
        obj._is_qq_official_platform = lambda pid: QQGroupManagerPlugin._is_qq_official_platform(obj, pid)
        self.assertTrue(QQGroupManagerPlugin._is_plugin_allowed_for_platform(obj, "qq1"))
        self.assertFalse(QQGroupManagerPlugin._is_plugin_allowed_for_platform(obj, "tg1"))
