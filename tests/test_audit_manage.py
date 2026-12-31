"""单元测试：审计查询与管理。"""
import json, tempfile, unittest
from pathlib import Path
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


class FakeReq:
    def __init__(self, query=None, payload=None):
        self.query = query or {}; self.payload = payload or {}; self.method = "POST"
    async def json(self, default=None): return self.payload


class AuditManageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.context = None; self.obj.data_dir = self.root; self.obj.config = {}
        self.obj._panel_last = {}
        self.obj.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.obj.store.init()
        self.obj.log_buffer = LogBuffer(200); self.obj._traffic = {}
        for i in range(3):
            self.obj.store.audit("INFO", "web/rules", f"rule change {i}")
        self.obj.store.audit("WARN", "moderation", "alert one")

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

    async def test_audit_log_filters_and_ids(self):
        self.set_req(query={"limit": "50", "category": "web*", "q": "change"})
        r = json.loads((await self.obj.web_audit_log()).body.decode())
        self.assertTrue(r["ok"]); self.assertEqual(r["total"], 3); self.assertEqual(len(r["audit"]), 3)
        self.assertTrue(all(a["id"] > 0 for a in r["audit"]))
        self.set_req(query={"level": "WARN"})
        r2 = json.loads((await self.obj.web_audit_log()).body.decode())
        self.assertEqual(r2["total"], 1); self.assertEqual(r2["audit"][0]["message"], "alert one")

    async def test_delete_single_audit(self):
        self.set_req(query={"level": "WARN"})
        r = json.loads((await self.obj.web_audit_log()).body.decode())
        aid = r["audit"][0]["id"]
        self.set_req({"id": aid, "confirm": True})
        d = json.loads((await self.obj.web_audit_log_delete()).body.decode())
        self.assertTrue(d["ok"]); self.assertEqual(d["deleted"], aid)
        # confirm required + not found
        self.set_req({"id": aid})
        d2 = json.loads((await self.obj.web_audit_log_delete()).body.decode())
        self.assertFalse(d2["ok"]); self.assertIn("confirm", d2["error"]["message"])
        self.set_req({"id": aid, "confirm": True})
        d3 = json.loads((await self.obj.web_audit_log_delete()).body.decode())
        self.assertFalse(d3["ok"]); self.assertIn("不存在", d3["error"]["message"])

    async def test_clear_filtered_and_all(self):
        # no filters and no all -> rejected
        self.set_req({"confirm": True})
        r = json.loads((await self.obj.web_audit_log_clear()).body.decode())
        self.assertFalse(r["ok"]); self.assertIn("all=true", r["error"]["message"])
        # clear filtered category web/*
        self.set_req({"confirm": True, "category": "web*"})
        r = json.loads((await self.obj.web_audit_log_clear()).body.decode())
        self.assertTrue(r["ok"]); self.assertEqual(r["cleared"], 3)
        left = self.obj.store.recent_audit(50)
        self.assertTrue(any(a["message"] == "alert one" for a in left))
        self.assertTrue(any(a["category"] == "audit" and "clear count=3" in a["message"] for a in left))
        # clear all
        self.set_req({"confirm": True, "all": True})
        r = json.loads((await self.obj.web_audit_log_clear()).body.decode())
        self.assertTrue(r["ok"])
        left2 = self.obj.store.recent_audit(50)
        self.assertEqual(len(left2), 1); self.assertIn("clear count=", left2[0]["message"])


if __name__ == "__main__":
    unittest.main()
