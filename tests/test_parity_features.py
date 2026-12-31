"""单元测试：1.x → 2.0 功能对齐。"""
import asyncio, json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from _util import QGM2, ROOT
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
from astrbot_plugin_qq_group_manager.qgm2.core.stats import StatsService
from astrbot_plugin_qq_group_manager.qgm2.core.members import MemberService
from astrbot_plugin_qq_group_manager.qgm2.core.lexicon import LexiconService
from astrbot_plugin_qq_group_manager.qgm2.core.rules import RulesService
from astrbot_plugin_qq_group_manager.qgm2.core.evidence import EvidenceService
from astrbot_plugin_qq_group_manager.qgm2.core.appeals import AppealService
from astrbot_plugin_qq_group_manager.qgm2.core.penalties import PenaltyService
from astrbot_plugin_qq_group_manager.qgm2.core.pipeline import ModerationPipeline
from astrbot_plugin_qq_group_manager.qgm2.core.moderation import ModerationEngine
from astrbot_plugin_qq_group_manager.qgm2.core.observability import LogBuffer
from astrbot_plugin_qq_group_manager.qgm2.core.rate_limit import MessageRateLimiter
from astrbot_plugin_qq_group_manager.qgm2.adapters.astrbot.events import extract_quote, InboundMessage


class FakeReq:
    def __init__(self, query=None, payload=None):
        self.query = query or {}; self._payload = payload or {}
    async def json(self, default=None):
        return self._payload


class FakeEvent:
    def __init__(self, sender="u_admin", text="", message=None, message_id="m1", role="admin"):
        self.message_str = text
        self.role = role
        self.message_obj = SimpleNamespace(message=message or [], message_id=message_id, raw_message={})
        self.sender = sender
        self.sent = []
    def get_group_id(self): return "g1"
    def get_platform_id(self): return ""
    def get_sender_id(self): return self.sender
    def get_sender_name(self): return "测试用户"
    def plain_result(self, text): return text
    async def send(self, chain): self.sent.append(chain)


class ParityFeatureTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.context = None
        self.obj.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.obj.store.init()
        self.obj.store.ensure_group("g1", alias="测试群", platform_id="")
        self.obj.data_dir = self.root; self.obj.config = {}; self.obj._panel_last = {}
        self.obj.stats = StatsService(self.obj.store)
        self.obj.members = MemberService(self.obj.store)
        self.obj.lexicons = LexiconService(self.obj.store)
        self.obj.rules = RulesService(self.obj.store)
        self.obj.evidence = EvidenceService(self.obj.store, self.root)
        self.obj.appeals = AppealService(self.obj.store)
        self.obj.penalties = PenaltyService(self.obj.store)
        self.obj.log_buffer = LogBuffer(100)
        self.obj._traffic = {}
        self.obj._recent_msgs = {}
        self.obj._report_guard = {}
        self.obj.rate_limiter = MessageRateLimiter(passive_max=50)
        self.obj.moderation = ModerationEngine()
        self.obj.pipeline = ModerationPipeline(self.obj.store, self.obj.moderation, None)
    async def asyncTearDown(self):
        self.tmp.cleanup()

    async def collect(self, gen):
        out = []
        async for x in gen:
            out.append(x)
        return out

    def all_text(self, ev, out):
        parts = [str(x) for x in out]
        for chain in getattr(ev, "sent", []) or []:
            for c in getattr(chain, "chain", []) or []:
                if getattr(c, "text", None):
                    parts.append(str(c.text))
        return "\n".join(parts)

    def set_req(self, query=None, payload=None):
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

    async def test_extract_quote_reply_component(self):
        from astrbot.api.message_components import Reply, Plain
        ev = FakeEvent(message=[Reply(id="REFIDX_1", message_str="引用标题", chain=[Plain("被举报的原文")])])
        q = extract_quote(ev)
        self.assertTrue(q.quoted)
        self.assertEqual(q.message_id, "REFIDX_1")
        self.assertIn("被举报的原文", q.text)

    async def test_extract_quote_raw_fallback(self):
        ev = FakeEvent(message=[])
        ev.message_obj.raw_message = {"message_reference": {"message_id": "m9"}, "msg_elements": [{"content": "原始引用内容"}]}
        q = extract_quote(ev)
        self.assertTrue(q.quoted)
        self.assertEqual(q.message_id, "m9")
        self.assertEqual(q.text, "原始引用内容")

    async def test_report_command_records_verdict(self):
        self.obj.store.set_group_setting("g1", "keywords", ["违规词"])
        self.obj.store.set_group_setting("g1", "report_enabled", True)
        self.obj.store.set_group_setting("g1", "dry_run", True)
        self.obj._remember_recent(InboundMessage(group_id="g1", user_id="u9", username="Bob", text="这是违规词测试", message_id="m9"))
        from astrbot.api.message_components import Reply, Plain
        ev = FakeEvent(sender="u1", message=[Reply(id="REFIDX_1", message_str="x", chain=[Plain("这是违规词测试")])])
        await self.collect(self.obj._impl_cmd_report(ev))
        rows = self.obj.store.recent_verdicts("g1", 5)
        self.assertTrue(rows and rows[0]["result"] == "violation", rows)
        self.assertEqual(rows[0]["user_id"], "u9")

    async def test_records_command_lists_and_detail(self):
        vid = self.obj.store.record_verdict("g1", "violation", user_id="u1", source="keyword",
                                            matched=["bad"], reason="hit", action="pending", content_text="bad content")
        ev = FakeEvent(sender="u_admin"); out = await self.collect(self.obj._impl_cmd_records(ev, "判定"))
        self.assertTrue(("记录与申诉" in self.all_text(ev, out) or "插件处理记录" in self.all_text(ev, out)), self.all_text(ev, out))
        ev = FakeEvent(sender="u1", role="member"); out = await self.collect(self.obj._impl_cmd_records(ev, "我的"))
        self.assertTrue(("记录与申诉" in self.all_text(ev, out) or "插件处理记录" in self.all_text(ev, out)), self.all_text(ev, out))
        ev = FakeEvent(sender="u_admin"); out = await self.collect(self.obj._impl_cmd_records(ev, "详情", str(vid)))
        self.assertIn("bad content", self.all_text(ev, out))

    async def test_appeal_command_and_admin_resolve(self):
        self.obj.store.set_group_setting("g1", "appeal_enabled", True)
        self.obj.store.set_group_setting("g1", "appeal_max_per_day", 5)
        vid = self.obj.store.record_verdict("g1", "violation", user_id="u1", source="keyword", result="violation") if False else None
        vid = self.obj.store.record_verdict("g1", "violation", user_id="u1", source="keyword", matched=[], reason="x", action="pending", content_text="x")
        ev = FakeEvent(sender="u1", role="member"); out = await self.collect(self.obj._impl_cmd_appeal(ev, str(vid), "我觉得不违规"))
        self.assertIn("已进入复核", self.all_text(ev, out))
        appeals = self.obj.store.list_appeals("g1", "pending")
        self.assertEqual(len(appeals), 1)
        ev = FakeEvent(sender="u_admin"); out = await self.collect(self.obj._impl_cmd_appeal(ev, "驳回", str(appeals[0]["id"])))
        self.assertIn("复核完成", self.all_text(ev, out))
        self.assertEqual(self.obj.store.list_appeals("g1", "pending"), [])

    async def test_admin_register_command(self):
        ev = FakeEvent(sender="u_admin"); out = await self.collect(self.obj._impl_cmd_admin_register(ev))
        self.assertIn("登记成功", self.all_text(ev, out))
        admins = self.obj.store.list_admins("g1")
        self.assertEqual(admins[0]["user_id"], "u_admin")
        ev = FakeEvent(sender="u_admin"); out = await self.collect(self.obj._impl_cmd_admin_register(ev, "取消"))
        self.assertIn("移除", self.all_text(ev, out))
        self.assertEqual(self.obj.store.list_admins("g1"), [])

    async def test_member_commands_and_lexicon_and_rules(self):
        self.obj.members.seen("g1", "u1", "Old", "Nick")
        out = await self.collect(self.obj._impl_cmd_members(FakeEvent(sender="u_admin"), "备注", "u1", "重点"))
        self.assertTrue(any("备注" in str(x) for x in out), out)
        self.assertEqual(self.obj.store.get_member("g1", "u1")["note"], "重点")
        out = await self.collect(self.obj._impl_cmd_members(FakeEvent(sender="u_admin"), "改名", "u1", "NewName"))
        self.assertEqual(self.obj.store.get_member("g1", "u1")["username"], "NewName")
        out = await self.collect(self.obj._impl_cmd_members(FakeEvent(sender="u_admin"), "删除", "u1"))
        self.assertIsNone(self.obj.store.get_member("g1", "u1"))
        # lexicon commands
        await self.collect(self.obj._impl_cmd_lexicon(FakeEvent(sender="u_admin"), "添加", "L1", "词1,词2"))
        await self.collect(self.obj._impl_cmd_lexicon(FakeEvent(sender="u_admin"), "重命名", "L1", "L2"))
        self.assertIsNotNone(self.obj.store.get_lexicon("L2"))
        out = await self.collect(self.obj._impl_cmd_lexicon(FakeEvent(sender="u_admin"), "测试", "这里有词1"))
        self.assertTrue(any("violation" in str(x) for x in out), out)
        await self.collect(self.obj._impl_cmd_lexicon(FakeEvent(sender="u_admin"), "停用", "L2"))
        self.assertEqual(self.obj.store.get_lexicon("L2")["enabled"], 0)
        # rules template
        out = await self.collect(self.obj._impl_cmd_rules(FakeEvent(sender="u_admin"), "模板", "基础", "应用"))
        self.assertTrue(any("新增" in str(x) for x in out), out)
        self.assertEqual(len(self.obj.rules.list("g1", enabled_only=False)), 3)

    async def test_status_subcommands(self):
        out = await self.collect(self.obj._impl_cmd_status(FakeEvent(sender="u_admin"), "修复"))
        self.assertTrue(any("integrity" in str(x) for x in out), out)
        out = await self.collect(self.obj._impl_cmd_status(FakeEvent(sender="u_admin"), "群"))
        self.assertTrue(any("群 ID" in str(x) for x in out), out)
        out = await self.collect(self.obj._impl_cmd_status(FakeEvent(sender="u_admin"), "日报"))
        self.assertTrue(any("今日数据" in str(x) for x in out), out)

    async def test_web_onboarding_about_schema(self):
        self.set_req({})
        r = json.loads((await self.obj.web_onboarding_get()).body.decode())
        self.assertTrue(r["ok"]); self.assertFalse(r["onboarding_completed"])
        self.set_req({}, {"action": "complete"})
        r = json.loads((await self.obj.web_onboarding_set()).body.decode()); self.assertTrue(r["ok"])
        self.set_req({})
        r = json.loads((await self.obj.web_onboarding_get()).body.decode()); self.assertTrue(r["onboarding_completed"])
        self.set_req({}, {"action": "reset"})
        r = json.loads((await self.obj.web_onboarding_set()).body.decode()); self.assertTrue(r["reset"])
        self.set_req({})
        r = json.loads((await self.obj.web_about_get()).body.decode()); self.assertTrue(r["ok"])
        r = json.loads((await self.obj.web_config_schema_get()).body.decode()); self.assertTrue(r["ok"]); self.assertIn("schema", r)


    async def test_template_image_preview_local_and_html(self):
        png = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000a49444154789c6300010000050001")
        abs_path = self.root / "local-test.png"; abs_path.write_bytes(png)
        self.set_req({}, {"image": {"source": "local", "path": str(abs_path)}, "variables": {"user": "小明"}})
        r = json.loads((await self.obj.web_templates_preview_image()).body.decode())
        self.assertTrue(r["ok"], r); self.assertTrue(r["preview_url"].startswith("data:image/png;base64,"))
        # relative path inside data_dir/templates
        tpl_dir = self.root / "templates"; tpl_dir.mkdir(exist_ok=True)
        (tpl_dir / "rel.png").write_bytes(png)
        self.set_req({}, {"image": {"source": "local", "path": "rel.png"}, "variables": {}})
        r = json.loads((await self.obj.web_templates_preview_image()).body.decode())
        self.assertTrue(r["ok"], r)
        # missing local file gives Chinese error
        self.set_req({}, {"image": {"source": "local", "path": str(self.root / "missing.png")}, "variables": {}})
        r = json.loads((await self.obj.web_templates_preview_image()).body.decode())
        self.assertFalse(r["ok"]); self.assertIn("图片预览失败", r["error"]["message"])
        # html source uses html_render + variables
        async def fake_render(tmpl, data, return_url=False, options=None, umo=None):
            assert "小明" in tmpl
            return str(abs_path)
        self.obj.html_render = fake_render
        self.set_req({}, {"image": {"source": "html", "html": "<b>{成员}</b>"}, "variables": {"user": "小明"}})
        r = json.loads((await self.obj.web_templates_preview_image()).body.decode())
        self.assertTrue(r["ok"], r); self.assertTrue(r["preview_url"].startswith("data:image/png;base64,"))
        # url validation
        self.set_req({}, {"image": {"source": "url", "url": "ftp://x"}, "variables": {}})
        r = json.loads((await self.obj.web_templates_preview_image()).body.decode())
        self.assertFalse(r["ok"]); self.assertIn("http", r["error"]["message"])
    async def test_web_parity_handlers(self):
        # rules transfer
        self.obj.store.ensure_group("g2")
        self.obj.rules.add("g1", "规则A")
        self.set_req({}, {"group_id": "g1", "target_group_ids": ["g2"]})
        r = json.loads((await self.obj.web_rules_transfer()).body.decode())
        self.assertTrue(r["ok"], r)
        self.assertEqual(len(self.obj.rules.list("g2")), 1)
        # lexicons
        self.set_req({}, {"name": "L1", "words": ["a", "b"], "enabled": True})
        json.loads((await self.obj.web_lexicons_set()).body.decode())
        self.set_req({}, {"name": "L1", "enabled": False})
        r = json.loads((await self.obj.web_lexicons_toggle()).body.decode()); self.assertTrue(r["ok"])
        self.set_req({}, {"old": "L1", "new": "L9"})
        r = json.loads((await self.obj.web_lexicons_rename()).body.decode()); self.assertTrue(r["ok"])
        self.set_req({"name": "L9"})
        r = json.loads((await self.obj.web_lexicons_export()).body.decode()); self.assertTrue(r["ok"]); self.assertEqual(r["words"], ["a", "b"])
        # members import/delete
        self.set_req({}, {"group_id": "g1", "text": "u1,Alice,备注\n u2,Bob"})
        r = json.loads((await self.obj.web_members_import()).body.decode()); self.assertEqual(r["imported"], 2)
        self.set_req({}, {"group_id": "g1", "openid": "u1"})
        r = json.loads((await self.obj.web_members_delete()).body.decode()); self.assertTrue(r["deleted"])
        # verdict prune + repair + purge
        self.obj.store.record_verdict("g1", "violation", user_id="u1", source="keyword", matched=[], reason="x", action="pending", content_text="x")
        self.set_req({}, {"keep_days": 1})
        r = json.loads((await self.obj.web_verdicts_prune()).body.decode()); self.assertTrue(r["ok"])
        self.set_req({}, {})
        r = json.loads((await self.obj.web_data_repair()).body.decode()); self.assertTrue(r["ok"])
        self.set_req({}, {"group_id": "g2", "confirm": True})
        r = json.loads((await self.obj.web_group_purge()).body.decode()); self.assertTrue(r["ok"])


class StorageParityTests(unittest.TestCase):
    def test_group_purge_and_repair(self):
        with tempfile.TemporaryDirectory() as td:
            st = SQLiteStore(Path(td) / "q.sqlite3"); st.init()
            st.ensure_group("g1")
            st.add_rule("g1", "x")
            st.record_verdict("g1", "violation", user_id="u1", source="keyword", matched=[], reason="r", action="pending", content_text="c")
            counts = st.purge_group("g1")
            self.assertGreater(counts["rules"], 0)
            self.assertIsNone(st.get_group("g1"))
            self.assertTrue(st.repair()["ok"])


if __name__ == "__main__":
    unittest.main()
