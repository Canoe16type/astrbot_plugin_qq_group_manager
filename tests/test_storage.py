"""单元测试：storage 相关测试。"""
import tempfile
import unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = SQLiteStore(self.root / "qgm2.sqlite3")
        self.store.init()

    def tearDown(self):
        self.tmp.cleanup()

    def test_schema_and_quick_check(self):
        self.assertEqual(self.store.get_meta("schema_version"), "2")
        self.assertTrue(self.store.quick_check())

    def test_global_and_group_settings(self):
        self.store.set_setting("log_level", "INFO")
        self.store.set_group_setting("g1", "audit_enabled", True)
        self.store.set_group_setting("g1", "keywords", ["广告", "刷屏"])
        self.assertEqual(self.store.get_setting("log_level"), "INFO")
        self.assertTrue(self.store.get_group_setting("g1", "audit_enabled"))
        self.assertEqual(self.store.all_group_settings("g1")["keywords"], ["广告", "刷屏"])
        self.assertEqual(self.store.all_group_settings("missing"), {})

    def test_groups_and_platform_id(self):
        self.store.ensure_group("g1", alias="测试群", platform_id="qq_official_1")
        self.store.ensure_group("g1", alias="新名字")
        row = self.store.get_group("g1")
        self.assertEqual(row["alias"], "测试群")
        self.assertEqual(row["platform_id"], "qq_official_1")
        self.assertEqual(len(self.store.list_groups()), 1)

    def test_verdicts_without_raw_text(self):
        vid = self.store.record_verdict("g1", "violation", user_id="u1", source="keyword",
                                        matched=["广告"], text_hash="abc", reason="keyword_hit")
        self.assertIsInstance(vid, int)
        rows = self.store.recent_verdicts("g1")
        self.assertEqual(rows[0]["result"], "violation")
        self.assertEqual(rows[0]["matched"], ["广告"])

    def test_audit_log(self):
        self.store.audit("INFO", "test", "line1\nline2")
        rows = self.store.recent_audit(1)
        self.assertEqual(rows[0]["message"], "line1 line2")


if __name__ == "__main__":
    unittest.main()
