"""单元测试：申诉模板与操作人变量。"""
import unittest, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.core.templates import DEFAULT_TEMPLATES, VAR_LABELS
from astrbot_plugin_qq_group_manager.qgm2.core.common import format_operator_markup


class AppealTemplateTests(unittest.TestCase):
    def test_result_templates_have_operator_and_markdown(self):
        for k in ("msg_appeal_accepted", "msg_appeal_rejected"):
            self.assertEqual(DEFAULT_TEMPLATES[k]["type"], "markdown")
            self.assertIn("{操作人}", DEFAULT_TEMPLATES[k]["default"])
        self.assertIn("msg_appeal_admin_pending", DEFAULT_TEMPLATES)
        self.assertIn("{at_admins}", DEFAULT_TEMPLATES["msg_appeal_admin_pending"]["default"])
        self.assertIn("at_admins", VAR_LABELS)

    def test_operator_markup(self):
        self.assertEqual(format_operator_markup(web=True), "网页管理员")
        class E:
            def get_sender_id(self): return "OPENID_ABC"
        self.assertEqual(format_operator_markup(E()), '<qqbot-at-user id="OPENID_ABC" />')
        self.assertEqual(format_operator_markup(None), "管理员")


if __name__ == "__main__":
    unittest.main()
