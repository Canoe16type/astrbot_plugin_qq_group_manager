"""单元测试：事件处理器冒烟。"""
import asyncio, json, tempfile, unittest
from pathlib import Path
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
from astrbot_plugin_qq_group_manager.qgm2.core.observability import LogBuffer


class FakeReq:
    def __init__(self, query=None, payload=None):
        self.query = query or {}; self._payload = payload or {}
    async def json(self, default=None):
        return self._payload


class HandlerSmokeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.obj.store.init()
        self.obj.store.ensure_group("g1", alias="测试群", platform_id="p1")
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
    async def call_ok(self, name, query=None):
        self.set_req(query or {})
        resp = await getattr(self.obj, name)()
        data = json.loads(resp.body.decode("utf-8"))
        self.assertTrue(data.get("ok") is True, f"{name}: {data}")
        return data

    async def test_post_handlers(self):
        await self.call_ok("web_settings_set") if False else None
        self.obj.members.seen("g1", "u1", "Alice", "AliceNick")
        # group settings
        self.set_req({}, {"group_id": "g1", "settings": {"audit_enabled": True, "mute_minutes": 10}})
        r = json.loads((await self.obj.web_group_settings_set()).body.decode()); self.assertTrue(r.get("ok"), r)
        self.assertTrue(self.obj.store.all_group_settings("g1").get("audit_enabled") is True)
        # global settings
        self.set_req({}, {"log_level": "INFO", "auto_backup": True})
        r = json.loads((await self.obj.web_settings_set()).body.decode()); self.assertTrue(r.get("ok"), r)
        # members update + mark left
        self.set_req({}, {"group_id": "g1", "openid": "u1", "note": "备注"})
        r = json.loads((await self.obj.web_members_update()).body.decode()); self.assertTrue(r.get("ok"), r)
        self.set_req({}, {"group_id": "g1", "openid": "u1"})
        r = json.loads((await self.obj.web_members_mark_left()).body.decode()); self.assertTrue(r.get("ok"), r)
        # rules
        self.set_req({}, {"group_id": "g1", "content": "刷屏", "severity": "normal", "mute_minutes": 10})
        r = json.loads((await self.obj.web_rules_add()).body.decode()); self.assertTrue(r.get("ok"), r)
        # lexicons
        self.set_req({}, {"name": "L1", "words": ["abc"], "enabled": True})
        r = json.loads((await self.obj.web_lexicons_set()).body.decode()); self.assertTrue(r.get("ok"), r)
        # appeals
        self.set_req({}, {"group_id": "g1", "user_id": "u1", "reason": "test"})
        r = json.loads((await self.obj.web_appeals_create()).body.decode()); self.assertTrue(r.get("ok"), r)
        aid = r.get("id") or r.get("appeal", {}).get("id")
        if aid:
            self.set_req({}, {"id": aid, "result": "rejected", "resolved_by": "test"})
            r = json.loads((await self.obj.web_appeals_resolve()).body.decode()); self.assertTrue(r.get("ok"), r)
        # backup create
        self.set_req({}, {})
        r = json.loads((await self.obj.web_backup_create()).body.decode()); self.assertTrue(r.get("ok"), r)

    async def test_get_handlers(self):
        await self.call_ok("web_status")
        await self.call_ok("web_diagnostics")
        await self.call_ok("web_settings_get")
        await self.call_ok("web_groups_get")
        await self.call_ok("web_stats_overview")
        await self.call_ok("web_stats_daily", {"days": "7"})
        await self.call_ok("web_stats_window", {"days": "7"})
        await self.call_ok("web_group_context", {"group_id": "g1"})
        await self.call_ok("web_templates_get", {"group_id": "g1"})
        await self.call_ok("web_members_get", {"group_id": "g1"})
        await self.call_ok("web_lexicons_get", {"group_id": "g1"})
        await self.call_ok("web_rules_get", {"group_id": "g1"})
        await self.call_ok("web_evidence_stats")
        await self.call_ok("web_evidence_list", {"group_id": "g1"})
        await self.call_ok("web_verdicts_get", {"group_id": "g1"})
        await self.call_ok("web_penalties_get", {"group_id": "g1"})
        await self.call_ok("web_appeals_get", {"group_id": "g1"})
        await self.call_ok("web_audit_log")
        await self.call_ok("web_logs_get")


if __name__ == "__main__":
    unittest.main()
