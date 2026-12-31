"""单元测试：词库 SQL 表迁移。"""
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
from astrbot_plugin_qq_group_manager.qgm2.core.lexicon import LexiconService, canonical_lexicon_json
from astrbot_plugin_qq_group_manager.qgm2.core.observability import LogBuffer


class FakeReq:
    def __init__(self, query=None, payload=None):
        self.query = query or {}; self.payload = payload or {}; self.method = "POST"
    async def json(self, default=None): return self.payload


class LexiconSqlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.db = self.root / "qgm2.sqlite3"
        self.store = SQLiteStore(self.db); self.store.init()
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.context = None; self.obj.data_dir = self.root; self.obj.config = {}
        self.obj._panel_last = {}
        self.obj.store = self.store
        self.obj.lexicons = LexiconService(self.store)
        self.obj.log_buffer = LogBuffer(200); self.obj._traffic = {}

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

    async def test_json_to_sql_conversion_on_init(self):
        # simulate a legacy row whose data_json still contains words/patterns
        with self.store._connect() as conn:
            conn.execute("INSERT INTO lexicons(name, kind, enabled, data_json, updated_at) VALUES(?,?,?,?,?)",
                         ("旧JSON词库", "mixed", 1, json.dumps({"words": ["广告", "引流"], "patterns": ["加微信"], "description": "desc"}), "2026-01-01T00:00:00Z"))
            conn.commit()
        store2 = SQLiteStore(self.db); store2.init()
        row = store2.get_lexicon("旧JSON词库")
        self.assertEqual(row["data"]["words"], ["广告", "引流"])
        self.assertEqual(row["data"]["patterns"], ["加微信"])
        self.assertEqual(row["data"]["description"], "desc")
        with store2._connect() as conn:
            entries = conn.execute("SELECT entry_type, value FROM lexicon_entries WHERE lexicon_id=?", (row["id"],)).fetchall()
            raw = conn.execute("SELECT data_json FROM lexicons WHERE id=?", (row["id"],)).fetchone()["data_json"]
        self.assertEqual(sorted((e["entry_type"], e["value"]) for e in entries),
                         [("regex", "加微信"), ("word", "广告"), ("word", "引流")])
        self.assertNotIn("words", raw); self.assertNotIn("patterns", raw)

    async def test_upsert_stores_rows_not_json_blob(self):
        row = self.store.upsert_lexicon("词库A", {"words": [" bad ", "bad", "广告"], "patterns": ["加.{0,3}微信"], "description": "d"}, "mixed", True)
        self.assertEqual(row["data"]["words"], ["bad", "广告"])
        with self.store._connect() as conn:
            raw = conn.execute("SELECT data_json FROM lexicons WHERE name=?", ("词库A",)).fetchone()["data_json"]
            cnt = conn.execute("SELECT COUNT(*) c FROM lexicon_entries WHERE lexicon_id=?", (row["id"] if "id" in row else self.store.get_lexicon("词库A")["id"],)).fetchone()["c"]
        self.assertNotIn("words", raw); self.assertNotIn("patterns", raw)
        self.assertEqual(cnt, 3)
        # rename keeps entries
        self.store.rename_lexicon("词库A", "词库B")
        self.assertEqual(self.store.get_lexicon("词库B")["data"]["words"], ["bad", "广告"])
        # delete cleans entries
        self.store.delete_lexicon("词库B")
        with self.store._connect() as conn:
            left = conn.execute("SELECT COUNT(*) c FROM lexicon_entries").fetchone()["c"]
        self.assertEqual(left, 0)

    async def test_group_entries_filter_and_cache(self):
        self.store.upsert_lexicon("A", {"words": ["甲", "乙"]}, "keywords", True)
        self.store.upsert_lexicon("B", {"words": ["丙"]}, "keywords", True)
        self.store.upsert_lexicon("Off", {"words": ["丁"]}, "keywords", False)
        self.store.ensure_group("g1")
        svc = self.obj.lexicons
        calls = {"n": 0}
        orig = self.store.lexicon_entries_for_names
        def wrapped(names=None):
            calls["n"] += 1
            return orig(names)
        self.store.lexicon_entries_for_names = wrapped
        w1 = svc.keywords_for_group("g1")
        self.assertEqual(set(w1), {"甲", "乙", "丙"})
        w2 = svc.keywords_for_group("g1")
        self.assertEqual(calls["n"], 1)  # cached
        # group setting changes enabled_lexicons -> cache key changes
        self.store.set_group_setting("g1", "enabled_lexicons", ["A"])
        self.assertEqual(set(svc.keywords_for_group("g1")), {"甲", "乙"})
        self.assertEqual(calls["n"], 2)
        # global lexicon enabled toggle bumps rev -> cache invalidates
        self.store.set_lexicon_enabled("A", False)
        self.assertEqual(svc.keywords_for_group("g1"), [])

    async def test_export_json_canonical_and_reimport(self):
        self.store.upsert_lexicon("导出测试", {"words": ["a", "b"], "patterns": ["x.*y"], "description": "d"}, "mixed", True)
        self.set_req(query={"name": "导出测试"})
        r = json.loads((await self.obj.web_lexicons_export()).body.decode())
        self.assertTrue(r["ok"])
        lex = r["lexicon"]
        self.assertEqual(lex["name"], "导出测试")
        self.assertEqual(lex["words"], ["a", "b"]); self.assertEqual(lex["patterns"], ["x.*y"])
        self.assertEqual(lex["default_enabled"], True)
        # re-import single canonical JSON
        raw = json.dumps(lex, ensure_ascii=False).encode()
        self.set_req({"filename": "导出测试.json", "data_base64": base64.b64encode(raw).decode()})
        r2 = json.loads((await self.obj.web_lexicons_import()).body.decode())
        self.assertTrue(r2["ok"], r2); self.assertTrue(r2["overwritten"])
        self.assertEqual(r2["count"], 3)
        # export all + import all array
        self.set_req(query={})
        allr = json.loads((await self.obj.web_lexicons_export_all()).body.decode())
        self.assertTrue(any(x["name"] == "导出测试" for x in allr["lexicons"]))
        raw_all = json.dumps(allr["lexicons"], ensure_ascii=False).encode()
        self.set_req({"filename": "lexicons.json", "data_base64": base64.b64encode(raw_all).decode()})
        r3 = json.loads((await self.obj.web_lexicons_import()).body.decode())
        self.assertTrue(r3["ok"], r3); self.assertEqual(r3["count"], len(allr["lexicons"]))


if __name__ == "__main__":
    unittest.main()
