"""单元测试：群规管理。"""
import tempfile
import unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore
from core.rules import RulesService


class RuleTests(unittest.TestCase):
    def test_add_list_prompt_delete_clear(self):
        with tempfile.TemporaryDirectory() as d:
            store = SQLiteStore(Path(d) / "qgm2.sqlite3"); store.init(); svc = RulesService(store)
            rid = svc.add("g1", "禁止广告", "high", 10)
            self.assertEqual(svc.list("g1")[0]["content"], "禁止广告")
            self.assertIn("禁止广告", svc.prompt_text("g1"))
            self.assertEqual(svc.add("g1", "禁止刷屏"), 2)
            self.assertEqual(len(svc.list("g1")), 2)
            self.assertTrue(svc.delete("g1", rid))
            self.assertEqual(svc.clear("g1"), 1)
            self.assertEqual(svc.list("g1"), [])


if __name__ == "__main__":
    unittest.main()
