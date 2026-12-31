"""单元测试：Plugin Page 元数据/前端资源。"""
import unittest
from _util import QGM2, ROOT


class PluginPageTests(unittest.TestCase):
    def test_official_page_files(self):
        self.assertTrue((ROOT / "views" / "qgm2" / "index.html").is_file())
        meta = (ROOT / "metadata.yaml").read_text(encoding="utf-8")
        self.assertIn("name: qgm2", meta); self.assertIn("target: plugin_page", meta); self.assertIn("title:", meta)


if __name__ == "__main__":
    unittest.main()
