"""单元测试：配置 schema 校验。"""
import json, unittest
from pathlib import Path
from _util import QGM2, ROOT


class ConfSchemaTests(unittest.TestCase):
    def test_schema_valid(self):
        p = ROOT / "_conf_schema.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        for group in ("admin", "log", "model", "storage"):
            self.assertEqual(d[group]["type"], "object")
            self.assertTrue(d[group]["items"])
        self.assertEqual(d["admin"]["items"]["admin_mode"]["default"], "any")


if __name__ == "__main__":
    unittest.main()
