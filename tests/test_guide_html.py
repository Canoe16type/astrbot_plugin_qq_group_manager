import unittest

from qgm.features.status.guide import render_guide


class GuideHtmlTest(unittest.TestCase):
    def test_render_guide_is_self_contained(self):
        html = render_guide()
        self.assertIn("<aside class=\"toc\">", html)
        self.assertIn("guide-search", html)
        self.assertIn("<h2", html)
        self.assertIn("<!doctype html>", html)
        self.assertIn('data-theme="dark"', render_guide("dark"))


if __name__ == "__main__":
    unittest.main()
