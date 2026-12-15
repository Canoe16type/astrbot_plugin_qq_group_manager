import unittest

from qgm.features.status.docs import render_doc


class DocsCenterTest(unittest.TestCase):
    def test_mit_page_has_capabilities_and_translation(self):
        d = render_doc("mit")
        self.assertIsNotNone(d)
        self.assertIn("能做什么", d["html"])
        self.assertIn("不能做什么", d["html"])
        self.assertIn("中文参考翻译", d["html"])
        self.assertNotIn('href="http', d["html"])

    def test_unknown_or_traversal_key_rejected(self):
        self.assertIsNone(render_doc("../metadata"))
        self.assertIsNone(render_doc("readme"))


if __name__ == "__main__":
    unittest.main()
