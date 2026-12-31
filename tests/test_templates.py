"""单元测试：通知模板核心。"""
import tempfile
import unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore
from core.templates import DEFAULT_TEMPLATES, default_format, render_variables, template_meta, VAR_LABELS


class TemplateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.store.init()

    def tearDown(self):
        self.tmp.cleanup()

    def test_95_builtin_templates(self):
        self.assertEqual(len(DEFAULT_TEMPLATES), 100)
        row = self.store.resolve_template("msg_help")
        self.assertEqual(row["scope"], "builtin")
        self.assertIn(row["type"], {"text", "markdown", "image"})

    def test_scope_precedence_and_reset(self):
        self.store.set_template("global", "msg_help", "markdown", "global help")
        self.assertEqual(self.store.resolve_template("msg_help", "g1")["scope"], "global")
        self.store.set_template("group", "msg_help", "text", "group help", group_id="g1")
        row = self.store.resolve_template("msg_help", "g1")
        self.assertEqual(row["scope"], "group"); self.assertEqual(row["content"], "group help")
        self.assertEqual(self.store.resolve_template("msg_help", "g2")["content"], "global help")
        self.store.reset_template("group", "msg_help", group_id="g1")
        self.assertEqual(self.store.resolve_template("msg_help", "g1")["content"], "global help")

    def test_render_variables(self):
        self.assertEqual(render_variables("hi {user} in {group}", {"user": "A", "group": "G"}), "hi A in G")

    def test_formats_and_validation(self):
        self.assertIn(default_format("msg_help")["type"], {"text", "markdown", "image"})
        self.store.set_template("group", "msg_help", "image", "caption",
                                {"source": "html", "html": "<b>hi</b>"}, group_id="g1")
        row = self.store.resolve_template("msg_help", "g1")
        self.assertEqual(row["type"], "image"); self.assertEqual(row["image"]["source"], "html")
        with self.assertRaises(ValueError):
            self.store.set_template("global", "msg_help", "image", "x", {"source": "url", "url": ""})
        with self.assertRaises(ValueError):
            self.store.set_template("global", "msg_help", "image", "x", {"source": "ftp", "url": "x"})
        with self.assertRaises(KeyError):
            self.store.resolve_template("no_such_key")

    def test_chinese_placeholders_and_meta(self):
        self.assertEqual(render_variables("你好 {成员}，欢迎来到 {群名}", {"user": "小明", "group": "测试群"}), "你好 小明，欢迎来到 测试群")
        self.assertEqual(render_variables("hi {成员} {user}", {"user": "A"}), "hi A A")
        meta = template_meta("msg_mute_success")
        self.assertEqual(meta["category"], "禁言")
        self.assertEqual(meta["name"], "成功")
        self.assertIn("时长文本", meta["variables"])
        self.assertEqual(template_meta("msg_records_table")["name"], "记录列表")
        self.assertEqual(template_meta("msg_records_table")["category"], "记录查询")
        self.assertIn("成员昵称", VAR_LABELS["username"])
        self.assertNotIn("{user}", DEFAULT_TEMPLATES["msg_mute_success"]["default"])
        self.assertIn("{成员昵称}", DEFAULT_TEMPLATES["msg_mute_success"]["default"])

    def test_render_variables_never_leaks_known_placeholders(self):
        out = render_variables("提醒 {成员} 命中 {规则} 判定 {严重度} 理由 {原因}", {
            "user": "小明", "rule": "C13 刷屏", "severity": "轻微", "reason": "灌水"})
        self.assertEqual(out, "提醒 小明 命中 C13 刷屏 判定 轻微 理由 灌水")
        # unsupplied known placeholders are cleaned instead of leaking
        out2 = render_variables("A:{成员} B:{severity} C:{unknown_var}", {"user": "A"})
        self.assertNotIn("{成员}", out2); self.assertNotIn("{severity}", out2)


if __name__ == "__main__":
    unittest.main()
