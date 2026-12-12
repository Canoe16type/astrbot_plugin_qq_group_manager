import unittest

from qgm.features.status.guide import _render_markdown, _split_row, render_guide


class GuideHtmlTest(unittest.TestCase):
    def test_github_alerts_render_as_cards(self):
        html, _ = _render_markdown("> [!TIP]\n> 第一行\n> 第二行")
        self.assertIn("alert-tip", html)
        self.assertIn("第一行", html)
        self.assertNotIn("[!TIP]", html)

    def test_flow_fence_renders_as_responsive_nodes(self):
        html, _ = _render_markdown("```flow\n开始\n│\n▼\n处理\n├── 通过 → 记录\n└── 拒绝 → 记录\n```")
        self.assertIn('class="flow"', html)
        self.assertIn('flow-arrow', html)
        self.assertIn('flow-branch', html)
        self.assertIn('flow-branches', html)
        self.assertIn('tone-', html)
        self.assertNotIn("▼", html)
        self.assertNotIn("│", html)

    def test_mindmap_fence_renders_as_tree(self):
        html, _ = _render_markdown("```mindmap\nQQ群管\n├─ 入门\n```")
        self.assertIn('class="mindmap"', html)
        self.assertIn("QQ群管", html)
        self.assertNotIn("├─", html)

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
