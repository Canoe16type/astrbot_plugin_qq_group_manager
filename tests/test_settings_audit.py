"""单元测试：settings audit 相关测试。"""
import json, re, tempfile, unittest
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
from astrbot_plugin_qq_group_manager.qgm2.core.settings import GLOBAL_SCHEMA, GROUP_SCHEMA, GROUP_DEFAULTS
from astrbot_plugin_qq_group_manager.qgm2.core.storage import SQLiteStore
from astrbot_plugin_qq_group_manager.qgm2.core.observability import LogBuffer
from astrbot_plugin_qq_group_manager.qgm2.core.rate_limit import MessageRateLimiter
from astrbot_plugin_qq_group_manager.qgm2.core.media_ingest import collect_media_text
from astrbot_plugin_qq_group_manager.qgm2.adapters.astrbot.media import MediaAttachment


class FakeReq:
    def __init__(self, query=None, payload=None):
        self.query = query or {}; self.message = ""; self.method = "POST"; self._payload = payload or {}
    async def json(self, default=None): return self._payload


class SettingsAuditTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.context = None; self.obj.data_dir = self.root; self.obj.config = {}
        self.obj._panel_last = {}
        self.obj.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.obj.store.init()
        self.obj.store.ensure_group("g1", platform_id="p1")
        self.obj.log_buffer = LogBuffer(500)
        self.obj.rate_limiter = MessageRateLimiter(passive_max=50)
        self.obj._recent_msgs = {}; self.obj._report_guard = {}; self.obj._traffic = {}
        self.obj.moderation = main_mod.ModerationEngine()
        self.obj.pipeline = main_mod.ModerationPipeline(self.obj.store, self.obj.moderation, None)
        self.obj.evidence = None; self.obj.day_log = None
        self.obj.appeals = None; self.obj.penalties = None
        self.obj.rules = None

    async def asyncTearDown(self):
        self.tmp.cleanup()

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

    async def test_global_defaults_cover_all_schema_keys(self):
        s = self.obj._settings()
        missing = [k for k in GLOBAL_SCHEMA if k not in s]
        self.assertEqual(missing, [])

    async def test_group_defaults_cover_all_schema_keys(self):
        self.assertEqual(sorted(set(GROUP_SCHEMA) - set(GROUP_DEFAULTS)), [])
        self.set_req({"group_id": "g1"})
        res = await self.obj.web_group_settings_get()
        data = json.loads(res.body.decode())
        self.assertTrue(data["ok"])
        self.assertEqual(sorted(set(GROUP_SCHEMA) - set(data["settings"])), [])

    async def test_ui_exposes_all_settings(self):
        legacy = ROOT / "views" / "qgm2" / "real.js"
        if not legacy.is_file():
            self.skipTest("legacy real.js UI removed; settings coverage for new app.js tracked separately")
        js = legacy.read_text(encoding="utf-8")
        ui = set()
        for _name, body in re.findall(r"const (F_\w+)=\[(.*?)\];", js, re.S):
            ui |= set(re.findall(r"^\s*\[?'([a-z_0-9]+)'", body, re.M))
        gb = re.search(r"const GROUP_BOOLS = \[(.*?)\];", js, re.S).group(1)
        ui |= set(re.findall(r"\['([a-z_0-9]+)'", gb))
        ui |= set(re.findall(r"qgmFieldScoped\('([a-z_0-9]+)'", js))
        ui |= set(re.findall(r'data-(?:setting|global|group-setting)="([a-z_0-9]+)"', js))
        ui |= set(re.findall(r"\b(?:num|txt|gb)\('([a-z_0-9]+)'", js))
        special = {"keywords", "enabled_lexicons", "whitelist"}  # dedicated editors
        self.assertEqual(sorted(set(GLOBAL_SCHEMA) - ui), [])
        self.assertEqual(sorted(set(GROUP_SCHEMA) - ui - special), [])

    async def test_voice_max_seconds_filters_long_voice(self):
        att = MediaAttachment(kind="voice", url="http://x", asr_text="hello", duration=120)
        out = await collect_media_text([att], enable_voice_text=True, stt_fn=None, voice_max_seconds=60)
        self.assertEqual(out, "")
        out2 = await collect_media_text([att], enable_voice_text=True, stt_fn=None, voice_max_seconds=300)
        self.assertIn("hello", out2)

    async def test_context_size_in_model_prompt(self):
        self.obj.store.set_group_setting("g1", "context_size", 3)
        self.obj._recent_msgs["g1"] = [
            {"sender_name": "甲", "text": "今天天气"},
            {"sender_name": "乙", "text": "上一句话"},
            {"sender_name": "丙", "text": "当前消息"},
        ]
        captured = {}
        class Resp:
            completion_text = '{"result":"normal","reason":"ok"}'
            usage = {}
        async def llm_generate(**kw):
            captured["prompt"] = kw.get("prompt", "")
            return Resp()
        self.obj.context = SimpleNamespace(llm_generate=llm_generate)
        cfg = {"model_id": "m1", "context_size": 3}
        await self.obj._call_moderation_model("g1", "当前消息", cfg, {})
        self.assertIn("上一句话", captured["prompt"])
        self.assertIn("当前消息", captured["prompt"])

    async def test_report_allow_appeal_blocks_report_verdict(self):
        from astrbot_plugin_qq_group_manager.qgm2.core.appeals import AppealService
        self.obj.appeals = AppealService(self.obj.store)
        self.obj.store.set_group_setting("g1", "appeal_enabled", True)
        self.obj.store.set_group_setting("g1", "report_allow_appeal", False)
        vid = self.obj.store.record_verdict("g1", "violation", user_id="u1", source="report:keyword",
                                            matched=[], reason="x", action="pending", content_text="x")
        ev = object.__new__(type("E", (), {}))
        ev.get_group_id = lambda: "g1"; ev.get_platform_id = lambda: ""; ev.get_sender_id = lambda: "u1"; ev.plain_result = lambda t: t
        out = []
        async for x in self.obj._impl_cmd_appeal(ev, str(vid), "申诉"):
            out.append(x)
        self.assertTrue(any("不允许申诉" in str(x) for x in out), out)
        self.assertEqual(self.obj.store.list_appeals("g1", "pending"), [])

    async def test_rejoin_setting_sync(self):
        self.set_req({}, {"group_id": "g1", "enabled": True})
        r = json.loads((await self.obj.web_members_rejoin_set()).body.decode())
        self.assertTrue(r["ok"])
        self.assertEqual(self.obj.store.get_group_setting("g1", "rejoin_notify"), True)
        self.set_req({"group_id": "g1"})
        r2 = json.loads((await self.obj.web_members_rejoin_get()).body.decode())
        self.assertTrue(r2["rejoin_notify"])

    async def test_approval_poll_fallback_stores_and_logs(self):
        class Client:
            async def get_join_requests(self, gid, limit=20):
                return {"requests": [{"member_openid": "u_new", "username": "新人", "verify_info": "想进群"}]}
            async def send_group_message(self, *a, **kw): return {"ok": True}
        orig = main_mod.get_qq_client
        main_mod.get_qq_client = lambda ctx, pid: Client()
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
            self.obj._approval_poll_last = {}
            self.obj.store.set_group_setting("g1", "approval_notify_group", True)
            self.obj.store.set_group_setting("g1", "approval_notify_buttons", False)
            await self.obj._run_approval_poll()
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
        rows = self.obj.store.list_join_requests("p1::g1", "pending")
        self.assertEqual(rows[0]["member_openid"], "u_new")
        logs = self.obj.log_buffer.query(limit=50)
        self.assertTrue(any(e["module"] == "approval" and e["op"] == "poll" and e["result"] == "new" for e in logs), logs)


if __name__ == "__main__":
    unittest.main()
