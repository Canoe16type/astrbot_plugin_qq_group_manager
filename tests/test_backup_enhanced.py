"""单元测试：备份与恢复增强。"""
import base64, json, sqlite3, tempfile, unittest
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
from astrbot_plugin_qq_group_manager.qgm2.core.backup import (
    backup_sqlite, list_backups, delete_backup, import_backup, restore_sqlite,
)
from astrbot_plugin_qq_group_manager.qgm2.core.observability import LogBuffer


class FakeReq:
    def __init__(self, query=None, payload=None):
        self.query = query or {}; self.payload = payload or {}; self.method = "POST"
    async def json(self, default=None): return self.payload


class BackupEnhancedTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.bdir = self.root / "backups"
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.context = None; self.obj.data_dir = self.root; self.obj.config = {}
        self.obj._panel_last = {}
        self.obj.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.obj.store.init()
        self.obj.log_buffer = LogBuffer(500)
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

    async def test_backup_kind_reason_labels_and_delete(self):
        info = backup_sqlite(self.obj.store, self.bdir, kind="manual", reason="manual")
        self.assertEqual(info["kind_label"], "手动创建")
        self.assertTrue((self.bdir / (info["name"] + ".json")).exists())
        rows = list_backups(self.bdir)
        self.assertEqual(rows[0]["kind_label"], "手动创建")
        self.assertEqual(rows[0]["reason_label"], "管理员手动点击创建")
        # auto backup reason
        auto = backup_sqlite(self.obj.store, self.bdir, kind="auto", reason="scheduled")
        labels = {r["name"]: r for r in list_backups(self.bdir)}
        self.assertEqual(labels[auto["name"]]["kind_label"], "自动定时备份")
        self.assertEqual(labels[auto["name"]]["reason_label"], "定时调度自动创建")
        # delete removes both sqlite and meta
        self.set_req({"name": info["name"], "confirm": True})
        r = json.loads((await self.obj.web_backup_delete()).body.decode())
        self.assertTrue(r["ok"], r)
        self.assertFalse((self.bdir / info["name"]).exists())
        self.assertFalse((self.bdir / (info["name"] + ".json")).exists())
        # missing confirm / invalid name
        self.set_req({"name": info["name"]})
        r = json.loads((await self.obj.web_backup_delete()).body.decode())
        self.assertFalse(r["ok"]); self.assertIn("confirm", r["error"]["message"])
        with self.assertRaises(ValueError):
            delete_backup(self.bdir, "../evil.sqlite3")

    async def test_restore_creates_labelled_safety_backup(self):
        info = backup_sqlite(self.obj.store, self.bdir, kind="manual", reason="manual")
        res = restore_sqlite(self.obj.store, self.bdir, info["name"])
        safety = res["safety_backup"]
        self.assertEqual(safety["kind"], "restore")
        self.assertEqual(safety["kind_label"], "恢复前自动备份")
        self.assertEqual(safety["reason_label"], "恢复备份前自动创建")

    async def test_import_backup_file_and_web_handler(self):
        info = backup_sqlite(self.obj.store, self.bdir, kind="manual", reason="manual")
        raw = (self.bdir / info["name"]).read_bytes()
        b64 = base64.b64encode(raw).decode()
        self.set_req({"filename": "my-old-backup.sqlite3", "data_base64": b64, "confirm": True})
        r = json.loads((await self.obj.web_backup_import()).body.decode())
        self.assertTrue(r["ok"], r)
        imported = r["backup"]
        self.assertTrue(imported["name"].startswith("qgm2-backup-import-"))
        self.assertEqual(imported["kind"], "import")
        self.assertEqual(imported["kind_label"], "导入")
        self.assertEqual(imported["reason_label"], "用户导入的备份文件")
        self.assertIn("my-old-backup.sqlite3", imported["note"])
        rows = {x["name"]: x for x in list_backups(self.bdir)}
        self.assertEqual(rows[imported["name"]]["kind_label"], "导入")
        # invalid payloads
        self.set_req({"filename": "x.sqlite3", "data_base64": base64.b64encode(b"not sqlite").decode(), "confirm": True})
        r = json.loads((await self.obj.web_backup_import()).body.decode())
        self.assertFalse(r["ok"]); self.assertIn("SQLite", r["error"]["message"])
        # valid sqlite but not this plugin's schema -> rejected
        bad_db = self.root / "other.sqlite3"
        c = sqlite3.connect(str(bad_db)); c.execute("create table x(a int)"); c.commit(); c.close()
        self.set_req({"filename": "other.sqlite3", "data_base64": base64.b64encode(bad_db.read_bytes()).decode(), "confirm": True})
        r = json.loads((await self.obj.web_backup_import()).body.decode())
        self.assertFalse(r["ok"]); self.assertIn("QQ 群管", r["error"]["message"])
        # no confirm
        self.set_req({"filename": "a.sqlite3", "data_base64": b64})
        r = json.loads((await self.obj.web_backup_import()).body.decode())
        self.assertFalse(r["ok"])
        with self.assertRaises(ValueError):
            import_backup(self.bdir, "x.sqlite3", b"")

    async def test_web_create_marks_manual(self):
        self.set_req({})
        r = json.loads((await self.obj.web_backup_create()).body.decode())
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["backup"]["kind"], "manual")
        self.assertEqual(r["backup"]["kind_label"], "手动创建")

    async def test_export_backup_file(self):
        info = backup_sqlite(self.obj.store, self.bdir, kind="manual", reason="manual")
        self.set_req(query={"name": info["name"]})
        res = await self.obj.web_backup_export()
        self.assertIsNotNone(res)
        self.assertTrue(hasattr(res, "path"))
        self.assertEqual(Path(res.path).name, info["name"])
        self.assertTrue(Path(res.path).is_file())
        # missing / traversal names
        self.set_req(query={"name": "../evil.sqlite3"})
        r = json.loads((await self.obj.web_backup_export()).body.decode())
        self.assertFalse(r["ok"]); self.assertIn("备份名不合法", r["error"]["message"])
        self.set_req(query={"name": "qgm2-backup-nope.sqlite3"})
        r = json.loads((await self.obj.web_backup_export()).body.decode())
        self.assertFalse(r["ok"]); self.assertIn("不存在", r["error"]["message"])


if __name__ == "__main__":
    unittest.main()
