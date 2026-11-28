"""AstrBot 最低版本与页面能力契约。"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class CompatContractTest(unittest.TestCase):
    def test_astrbot_min_version_for_plugin_pages(self):
        meta = (ROOT / "metadata.yaml").read_text(encoding="utf-8")
        m = re.search(r"astrbot_version:\s*\"([^\"]+)\"", meta)
        self.assertIsNotNone(m)
        version = m.group(1)
        self.assertIn("4.24.1", version)
        self.assertNotIn("4.16.0", version)

    def test_readme_documents_version_tiers(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("4.24.1", readme)
        self.assertIn("4.25.3", readme)
        self.assertIn("4.30.0", readme)
        self.assertIn("不予推荐", readme)


if __name__ == "__main__":
    unittest.main()
