"""单元测试：report flow 相关测试。"""
import asyncio, tempfile, unittest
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
from astrbot_plugin_qq_group_manager.qgm2.core.stats import StatsService
from astrbot_plugin_qq_group_manager.qgm2.core.members import MemberService
from astrbot_plugin_qq_group_manager.qgm2.core.lexicon import LexiconService
from astrbot_plugin_qq_group_manager.qgm2.core.penalties import PenaltyService
from astrbot_plugin_qq_group_manager.qgm2.core.pipeline import ModerationPipeline
from astrbot_plugin_qq_group_manager.qgm2.core.moderation import ModerationEngine
from astrbot_plugin_qq_group_manager.qgm2.core.observability import LogBuffer
from astrbot_plugin_qq_group_manager.qgm2.core.rate_limit import MessageRateLimiter
from astrbot_plugin_qq_group_manager.qgm2.adapters.astrbot.events import InboundMessage, extract_quote


class FakeEvent:
    def __init__(self, sender="u1", message=None, message_id="evt1"):
        self.message_str = ""
        self.role = "member"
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
        for chain in self.sent:
            for comp in getattr(chain, "chain", []) or []:
                t = getattr(comp, "text", None)
                if t: out.append(str(t))
        return "\n".join(out)


class FakeClient:
    def __init__(self):
        self.calls = []
    async def delete_message(self, gid, mid): self.calls.append(("delete", mid)); return {"ok": True}
    async def restrict_chat_setting(self, gid, uid, **kw): self.calls.append(("mute", uid, kw)); return {"ok": True}
    async def send_group_message(self, gid, text, **kw): self.calls.append(("send", text)); return {"ok": True}


class ReportFlowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.context = None; self.obj.data_dir = self.root; self.obj.config = {}
        self.obj._panel_last = {}
        self.obj.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.obj.store.init()
        self.obj.store.set_setting("model_cache_enabled", False)
        self.obj.store.ensure_group("g1", platform_id="")
        self.obj.stats = StatsService(self.obj.store)
        self.obj.members = MemberService(self.obj.store)
        self.obj.lexicons = LexiconService(self.obj.store)
        self.obj.penalties = PenaltyService(self.obj.store)
        self.obj.appeals = None; self.obj.rules = None; self.obj.evidence = None; self.obj.day_log = None
        self.obj.log_buffer = LogBuffer(500)
        self.obj._traffic = {}; self.obj._recent_msgs = {}; self.obj._report_guard = {}; self.obj._report_pending = set()
        self.obj.rate_limiter = MessageRateLimiter(passive_max=50, active_per_minute=50)
        self.obj.moderation = ModerationEngine()
        self.obj.pipeline = ModerationPipeline(self.obj.store, self.obj.moderation, None)

    async def asyncTearDown(self):
        self.tmp.cleanup()

    async def collect(self, gen):
        return [x async for x in gen]

    async def _quote(self, text="这是违规词测试", mid="m9"):
        from astrbot.api.message_components import Reply, Plain
        self.obj._remember_recent(InboundMessage(group_id="g1", user_id="u9", username="Bob", text=text, message_id=mid))
        return FakeEvent(message=[Reply(id="REFIDX_1", message_str="x", chain=[Plain(text)])])

    async def test_report_ack_dry_run_and_verdict_fields(self):
        self.obj.store.set_group_setting("g1", "keywords", ["违规词"])
        self.obj.store.set_group_setting("g1", "dry_run", True)
        self.obj.store.set_group_setting("g1", "report_ack_enabled", True)
        ev = await self._quote()
        await self.collect(self.obj._impl_cmd_report(ev))
        sent = ev.all_text()
        self.assertIn("收到举报", sent)
        rows = self.obj.store.recent_verdicts("g1", 5)
        row = self.obj.store.get_verdict(rows[-1]["id"])
        self.assertEqual(row["msg_id"], "m9")
        self.assertEqual(row["reporter"], "u1")
        self.assertEqual(row["dry_run"], 1)
        self.assertEqual(row["executed"], 0)
        self.assertEqual(row["skipped_reason"], "dry_run")

    async def test_report_duplicate_message_not_judged_twice(self):
        self.obj.store.set_group_setting("g1", "keywords", ["违规词"])
        self.obj.store.record_verdict("g1", "violation", user_id="u9", source="keyword", matched=["违规词"],
                                      reason="hit", action="dry_run", content_text="x", msg_id="m9")
        ev = await self._quote()
        out = await self.collect(self.obj._impl_cmd_report(ev))
        self.assertTrue(any(("处理过" in str(x) or "不会重复判定" in str(x)) for x in out), out)
        self.assertEqual(len(self.obj.store.recent_verdicts("g1", 20)), 1)

    async def test_report_layer_off_message(self):
        self.obj.store.set_group_setting("g1", "enable_keyword", True)
        self.obj.store.set_group_setting("g1", "enable_model", False)
        self.obj.store.set_group_setting("g1", "report_ack_enabled", False)
        ev = FakeEvent(message=[])
        ev.message_obj.raw_message = {"message_reference": {"message_id": "m8"}, "msg_elements": [{"content": "普通聊天内容"}]}
        await self.collect(self.obj._impl_cmd_report(ev))
        sent = ev.all_text()
        self.assertTrue("模型" in sent, sent)

    async def test_report_image_quote_vision(self):
        from astrbot.api.message_components import Reply, Image
        self.obj.store.set_group_setting("g1", "enable_vision", True)
        self.obj.store.set_group_setting("g1", "report_ack_enabled", False)
        async def fake_vision(gid, urls, cfg):
            return {"result": "violation", "reason": "图片含广告"}
        self.obj._vision_review = fake_vision
        ev = FakeEvent(message=[Reply(id="REFIDX_2", message_str="", chain=[Image(file="http://x/1.png")])])
        await self.collect(self.obj._impl_cmd_report(ev))
        self.assertIn("http://x/1.png", extract_quote(ev).images)
        rows = self.obj.store.recent_verdicts("g1", 5)
        self.assertTrue(rows and rows[-1]["result"] == "violation", rows)
        row = self.obj.store.get_verdict(rows[-1]["id"])
        self.assertTrue(str(row["source"]).startswith("report:vision"), row["source"])

    async def test_report_smart_force_mute_and_penalty(self):
        client = FakeClient()
        orig = main_mod.get_qq_client
        main_mod.get_qq_client = lambda ctx, pid: client
        try:
            _rt_mod.get_qq_client = main_mod.get_qq_client
            try: _rt_msg_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_ing_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_mod_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_tpl_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_ts_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_ab_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_ev_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
        except Exception:
            pass
        _tasks_mod.get_qq_client = main_mod.get_qq_client
        _wh_mod.get_qq_client = main_mod.get_qq_client
        try:
            self.obj.store.set_group_setting("g1", "keywords", ["违规词"])
            self.obj.store.set_group_setting("g1", "dry_run", False)
            self.obj.store.set_group_setting("g1", "moderation_action", "notice")
            self.obj.store.set_group_setting("g1", "report_ack_enabled", False)
            self.obj.store.set_setting("smart_penalty", True)
            self.obj.store.set_setting("smart_force_mute_priors", 5)
            self.obj.store.set_setting("smart_tier_bump_at", 2)
            self.obj.store.set_group_setting("g1", "report_manual_review", False)
            # two prior violations for u9 so force threshold triggers
            for _ in range(5):
                self.obj.store.record_verdict("g1", "violation", user_id="u9", source="keyword", matched=["违规词"],
                                              reason="hit", action="recall", content_text="x")
            ev = await self._quote()
            await self.collect(self.obj._impl_cmd_report(ev))
            self.assertTrue(any(c[0] == "mute" for c in client.calls), client.calls)
            rows = self.obj.store.recent_verdicts("g1", 5)
            row = self.obj.store.get_verdict(rows[-1]["id"])
            self.assertEqual(row["executed"], 1)
            self.assertIn(row["action"], {"mute", "recall_mute"}, row["action"])
        finally:
            main_mod.get_qq_client = orig
            try:
                _rt_mod.get_qq_client = main_mod.get_qq_client
                try: _rt_msg_mod.get_qq_client = _rt_mod.get_qq_client
                except Exception: pass
                try: _rt_ing_mod.get_qq_client = _rt_mod.get_qq_client
                except Exception: pass
                try: _rt_mod_mod.get_qq_client = _rt_mod.get_qq_client
                except Exception: pass
                try: _rt_tpl_mod.get_qq_client = _rt_mod.get_qq_client
                except Exception: pass
                try: _rt_ts_mod.get_qq_client = _rt_mod.get_qq_client
                except Exception: pass
                try: _rt_ab_mod.get_qq_client = _rt_mod.get_qq_client
                except Exception: pass
                try: _rt_ev_mod.get_qq_client = _rt_mod.get_qq_client
                except Exception: pass
            except Exception:
                pass
            _tasks_mod.get_qq_client = main_mod.get_qq_client
            _wh_mod.get_qq_client = main_mod.get_qq_client

    async def test_report_clean_respects_reply_when_clean(self):
        self.obj.store.set_group_setting("g1", "enable_model", True)
        self.obj.store.set_group_setting("g1", "report_ack_enabled", False)
        self.obj.store.set_group_setting("g1", "reply_when_clean", False)
        async def fake_model(gid, text, cfg, res):
            return {"result": "normal", "reason": "ok", "prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
        self.obj.pipeline.model_caller = fake_model
        ev = FakeEvent(message=[])
        ev.message_obj.raw_message = {"message_reference": {"message_id": "m7"}, "msg_elements": [{"content": "正常聊天"}]}
        await self.collect(self.obj._impl_cmd_report(ev))
        self.assertEqual(ev.sent, [])

    async def test_default_common_ban_and_model_category_parsing(self):
        settings = self.obj._settings()
        self.assertIn("L4 极严重", settings["common_ban"])
        self.assertIn("C10 广告与引流", settings["common_ban"])
        class Resp:
            completion_text = '{"result":"violation","reason":"发广告","category_code":"C10","severity":"low","confidence":0.82}'
            usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
        captured = {}
        async def llm_generate(**kw):
            captured["prompt"] = kw.get("prompt", "")
            return Resp()
        self.obj.context = SimpleNamespace(llm_generate=llm_generate)
        res = await self.obj._call_moderation_model("g1", "加微信领福利", {"model_id": "m1"}, {})
        self.assertEqual(res["category_code"], "C10")
        self.assertIn("C10 广告与引流", res["category_public"])
        self.assertEqual(res["severity"], "low")
        self.assertAlmostEqual(res["confidence"], 0.82)
        self.assertIn("C1–C23", captured["prompt"])
        self.assertIn("category_code", captured["prompt"])
        # C1-C6 must be forced to high; invalid code dropped
        class Resp2:
            completion_text = '{"result":"violation","reason":"x","category_code":"C1","severity":"low","confidence":0.9}'
            usage = {}
        async def llm_generate2(**kw): return Resp2()
        self.obj.context = SimpleNamespace(llm_generate=llm_generate2)
        res2 = await self.obj._call_moderation_model("g1", "x", {"model_id": "m1"}, {})
        self.assertEqual(res2["severity"], "high")
        class Resp3:
            completion_text = '{"result":"violation","reason":"x","category_code":"C99","severity":"low"}'
            usage = {}
        async def llm_generate3(**kw): return Resp3()
        self.obj.context = SimpleNamespace(llm_generate=llm_generate3)
        res3 = await self.obj._call_moderation_model("g1", "x", {"model_id": "m1"}, {})
        self.assertEqual(res3["category_code"], "")
        self.assertEqual(res3["category_public"], "")


    async def test_report_model_category_in_dry_run_receipt(self):
        self.obj.store.set_group_setting("g1", "enable_model", True)
        self.obj.store.set_group_setting("g1", "dry_run", True)
        self.obj.store.set_group_setting("g1", "report_ack_enabled", False)
        async def fake_model(gid, text, cfg, res):
            return {"result": "violation", "reason": "发广告", "category_code": "C10",
                    "category_label": "C10 广告与引流", "category_public": "C10 广告与引流（外链推广、拉人进群、微商带货、二维码导流）",
                    "severity": "low", "severity_label": "轻微违规", "confidence": 0.8,
                    "prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
        self.obj.pipeline.model_caller = fake_model
        ev = await self._quote(text="加微信领福利")
        await self.collect(self.obj._impl_cmd_report(ev))
        sent = ev.all_text()
        self.assertIn("C10 广告与引流", sent)
        rows = self.obj.store.recent_verdicts("g1", 5)
        row = self.obj.store.get_verdict(rows[-1]["id"])
        self.assertEqual(row["category_code"], "C10")
        self.assertEqual(row["severity"], "low")
        self.assertAlmostEqual(row["confidence"], 0.8)


if __name__ == "__main__":
    unittest.main()
