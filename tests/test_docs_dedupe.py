"""单元测试：文档中心去重与 doc_id 唯一。"""
import unittest, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.interfaces.astrbot.web_handlers import WebAPIHandlers


class DocsDedupeTests(unittest.TestCase):
    def test_list_project_docs_no_duplicate_content_or_ids(self):
        class Dummy: pass
        rows = WebAPIHandlers._list_project_docs(Dummy())
        titles = [r["title"] for r in rows]
        self.assertEqual(len(titles), len(set(titles)), titles)
        ids = [r["id"] for r in rows]
        self.assertEqual(len(ids), len(set(ids)), ids)
        self.assertEqual(titles.count("免责声明与数据来源声明（DISCLAIMER）"), 1)
        self.assertEqual(titles.count("内置词库来源与数据用途"), 1)


if __name__ == "__main__":
    unittest.main()
