import unittest

from qgm.features.status.guide import _split_row, render_guide


class GuideHtmlTest(unittest.TestCase):
    def test_render_guide_is_self_contained(self):
        html = render_guide()
        self.assertIn("<aside class=\"toc\">", html)
        self.assertIn("guide-search", html)
        self.assertIn("<h2", html)
        self.assertIn("<!doctype html>", html)
        self.assertIn('data-theme="dark"', render_guide("dark"))

    def test_table_escaped_pipe(self):
        self.assertEqual(_split_row(r"| `/群管 记录 禁言 [@用户\|OpenID]` | x |"), ["`/群管 记录 禁言 [@用户|OpenID]`", "x"])

    def test_toc_nesting_and_anchor_targets(self):
        import re
        html = render_guide()
        self.assertIn('<ul><li><a href="#', html)
        ids = set(re.findall(r'id="([^"]+)"', html))
        anchors = set(re.findall(r'data-anchor="([^"]+)"', html))
        hrefs = set(re.findall(r'href="#([^"]+)"', html))
        self.assertEqual(sorted(anchors - ids), [])
        self.assertEqual(sorted(hrefs - ids), [])


if __name__ == "__main__":
    unittest.main()
