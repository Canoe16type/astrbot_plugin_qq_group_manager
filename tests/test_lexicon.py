"""单元测试：词库管理。"""
import tempfile
import unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore
from core.lexicon import LexiconService


class LexiconTests(unittest.TestCase):
    def test_upsert_and_group_selection(self):
        with tempfile.TemporaryDirectory() as d:
            store = SQLiteStore(Path(d) / "qgm2.sqlite3"); store.init(); svc = LexiconService(store)
            row = svc.upsert_keywords("广告", ["广告", " 广告 ", "引流"])
            self.assertEqual(row["data"]["words"], ["广告", "引流"])
            svc.upsert_keywords("其它", ["刷屏"])
            self.assertEqual(set(svc.keywords_for_group("g1")), {"广告", "引流", "刷屏"})
            store.set_group_setting("g1", "enabled_lexicons", ["广告"])
            self.assertEqual(set(svc.keywords_for_group("g1")), {"广告", "引流"})
            self.assertTrue(svc.delete("广告"))
            self.assertEqual(svc.keywords_for_group("g1"), [])
            store.set_group_setting("g1", "enabled_lexicons", [])
            self.assertEqual(svc.keywords_for_group("g1"), ["刷屏"])


if __name__ == "__main__":
    unittest.main()
