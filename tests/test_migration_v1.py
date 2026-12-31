"""单元测试：1.x → 2.0 数据迁移。"""
import json, tempfile, unittest
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.core.storage import SQLiteStore
from astrbot_plugin_qq_group_manager.qgm2.core.migration_v1 import migrate_v1_data


class MigrationV1Tests(unittest.TestCase):
    def test_migrate_core_files_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td); old = td/"astrbot_plugin_qq_group_manager"; v2 = td/"v2_data"
            old.mkdir(); v2.mkdir()
            (old/"known_groups.json").write_text(json.dumps({"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA": "测试群"}), encoding="utf-8")
            (old/"mod_group_meta.json").write_text(json.dumps({"groups": {"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA": {"platform_id": "botA", "name": "测试群"}}, "bots": {"botA": {}}}), encoding="utf-8")
            (old/"members.json").write_text(json.dumps({"version": 1, "groups": {"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA": {"U1": {"openid": "U1", "nickname": "阿一", "msg_count": 5, "status": "active", "first_seen": 1, "last_seen": 2}}}}), encoding="utf-8")
            (old/"member_stats.json").write_text(json.dumps({"version": 1, "groups": {"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA": {"U1": {"join_count": 2, "leave_count": 1}}}}), encoding="utf-8")
            (old/"mod_settings.json").write_text(json.dumps({"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA": {"dry_run": True, "context_size": 9, "variant_check": True, "unknown_key": 1}}), encoding="utf-8")
            (old/"mod_rules.json").write_text(json.dumps({"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA": [{"name": "引人不适", "desc": "测试", "severity": "low", "seconds": 600, "enabled": True, "keywords": ["辱骂"]}]}), encoding="utf-8")
            (old/"mod_templates.json").write_text(json.dumps({"global": {"msg_help": "帮助文本"}, "groups": {"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA": {"msg_join_request_notify": "新申请 {count}"}}}), encoding="utf-8")
            (old/"msg_formats.json").write_text(json.dumps({"msg_help": {"type": "markdown"}}), encoding="utf-8")
            (old/"mod_verdicts.jsonl").write_text(json.dumps({"group": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "msg_id": "m1", "target": "U1", "target_name": "阿一", "text": "测试文本", "violation": True, "basis": "rule", "action": "warn", "created_at": 100, "confidence": 0.8})+"\n", encoding="utf-8")
            (old/"appeals.json").write_text(json.dumps({"items": [{"verdict_id": 1, "group": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "sender": "U1", "status": "pending", "created_at": 101}]}), encoding="utf-8")
            st = SQLiteStore(v2/"qgm2.sqlite3"); st.init()
            s1 = migrate_v1_data(st, v2)
            self.assertTrue(s1["found"])
            self.assertGreaterEqual(s1["groups"], 1); self.assertEqual(s1["members"], 1)
            self.assertEqual(s1["settings"], 3)  # dry_run/context_size/variant_enabled
            self.assertEqual(s1["rules"], 1); self.assertEqual(s1["templates"], 2)
            self.assertEqual(s1["verdicts"], 1); self.assertEqual(s1["appeals"], 1)
            self.assertEqual(st.get_group_setting("botA::AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "context_size"), 9)
            self.assertTrue(st.get_group_setting("botA::AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "variant_enabled"))
            self.assertEqual(len(st.list_rules("botA::AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")), 1)
            # 幂等：第二次不应重复插入
            s2 = migrate_v1_data(st, v2)
            self.assertEqual(s2["members"], 0); self.assertEqual(s2["verdicts"], 0); self.assertEqual(s2["templates"], 0)


    def test_upload_zip_v1_files(self):
        import base64, io, zipfile
        from astrbot_plugin_qq_group_manager.qgm2.core.migration_v1 import import_v1_upload
        with tempfile.TemporaryDirectory() as td:
            td = Path(td); v2 = td/"v2"; v2.mkdir()
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("astrbot_plugin_qq_group_manager/known_groups.json", json.dumps({"BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB": "平台兜底"}))
                z.writestr("astrbot_plugin_qq_group_manager/mod_group_meta.json", json.dumps({"groups": {"BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB": {"platform_id": "p", "name": "真实群名", "name_state": "ok"}}}))
                z.writestr("astrbot_plugin_qq_group_manager/members.json", json.dumps({"version": 1, "groups": {"BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB": {"U": {"openid": "U", "nickname": "用户"}}}}))
            b64 = base64.b64encode(buf.getvalue()).decode()
            st = SQLiteStore(v2/"qgm2.sqlite3"); st.init()
            sm = import_v1_upload(st, v2, [{"name": "backup.zip", "data": b64}])
            self.assertEqual(sm["uploaded_files"], 3)
            self.assertEqual(sm["members"], 1)
            self.assertEqual(sm["groups"], 1)
            with self.assertRaises(ValueError):
                import_v1_upload(st, v2, [{"name": "x.txt", "data": base64.b64encode(b"hello").decode()}])


if __name__ == "__main__":
    unittest.main()
