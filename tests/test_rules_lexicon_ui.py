"""单元测试：群规/词库前端交互。"""
import base64, json, tempfile, unittest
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
from astrbot_plugin_qq_group_manager.qgm2.core.lexicon import LexiconService
from astrbot_plugin_qq_group_manager.qgm2.core.rules import RulesService
from astrbot_plugin_qq_group_manager.qgm2.core.observability import LogBuffer

OLD_LEX = ROOT / "lexicons"


class FakeReq:
    def __init__(self, query=None, payload=None):
        self.query = query or {}; self.payload = payload or {}; self.method = "POST"
    async def json(self, default=None): return self.payload


class RulesLexiconUiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.context = None; self.obj.data_dir = self.root; self.obj.config = {}
        self.obj._panel_last = {}
        self.obj.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.obj.store.init()
        self.obj.store.ensure_group("g1")
        self.obj.rules = RulesService(self.obj.store)
        self.obj.lexicons = LexiconService(self.obj.store)
        self.obj.log_buffer = LogBuffer(200)
        self.obj._traffic = {}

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

    async def test_rule_templates_list_and_apply_dedup(self):
        self.set_req(query={})
        r = json.loads((await self.obj.web_rules_templates()).body.decode())
        self.assertTrue(r["ok"])
        names = [t["name"] for t in r["templates"]]
        self.assertEqual(names, ["基础", "严格广告", "宽松闲聊"])
        basic = r["templates"][0]
        self.assertEqual(len(basic["rules"]), 3)
        self.assertEqual(basic["rules"][0]["name"], "广告/拉人")
        self.assertEqual(basic["rules"][0]["mute_minutes"], 10)
        self.set_req({"group_id": "g1", "name": "基础"})
        r = json.loads((await self.obj.web_rules_apply_template()).body.decode())
        self.assertTrue(r["ok"]); self.assertEqual(r["added"], 3); self.assertEqual(r["total"], 3)
        # applying again does not duplicate
        r2 = json.loads((await self.obj.web_rules_apply_template()).body.decode())
        self.assertEqual(r2["added"], 0); self.assertEqual(r2["total"], 3)
        # unknown template
        self.set_req({"group_id": "g1", "name": "不存在"})
        r3 = json.loads((await self.obj.web_rules_apply_template()).body.decode())
        self.assertFalse(r3["ok"]); self.assertIn("没有模板", r3["error"]["message"])

    async def test_import_legacy_lexicon_json_via_web(self):
        raw = (OLD_LEX / "abuse.json").read_bytes()
        b64 = base64.b64encode(raw).decode()
        self.set_req({"filename": "abuse.json", "data_base64": b64})
        r = json.loads((await self.obj.web_lexicons_import()).body.decode())
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["name"], "辱骂攻击"); self.assertEqual(r["kind"], "keywords")
        self.assertEqual(r["count"], 286); self.assertTrue(r["enabled"])
        self.assertFalse(r["overwritten"])
        # overwrite same name allowed with flag
        self.set_req({"filename": "abuse.json", "data_base64": b64})
        r2 = json.loads((await self.obj.web_lexicons_import()).body.decode())
        self.assertTrue(r2["overwritten"])
        # regex file preserves patterns and default disabled
        rx = base64.b64encode((OLD_LEX / "regex.json").read_bytes()).decode()
        self.set_req({"filename": "regex.json", "data_base64": rx})
        r3 = json.loads((await self.obj.web_lexicons_import()).body.decode())
        self.assertTrue(r3["ok"], r3)
        self.assertEqual(r3["kind"], "regex"); self.assertEqual(r3["count"], 3); self.assertFalse(r3["enabled"])
        # invalid json
        self.set_req({"filename": "x.json", "data_base64": base64.b64encode(b"not json").decode()})
        r4 = json.loads((await self.obj.web_lexicons_import()).body.decode())
        self.assertFalse(r4["ok"]); self.assertIn("JSON", r4["error"]["message"])


if __name__ == "__main__":
    unittest.main()
