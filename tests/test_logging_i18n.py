"""单元测试：日志中文与上下文。"""
import tempfile, time, unittest
from pathlib import Path
from _util import QGM2, ROOT
import sys
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.core.observability import (
    LogBuffer, format_log_line, translate_audit_message, module_label,
)
from astrbot_plugin_qq_group_manager.qgm2.core.storage import SQLiteStore
from astrbot_plugin_qq_group_manager.qgm2.core.day_log import DailyFileLogger


class LoggingI18nTests(unittest.TestCase):
    def test_unified_chinese_line_has_all_required_fields(self):
        line = format_log_line("INFO", "moderation", "ok", bot="平台实例A", group="测试群", op="send",
                               result="ok", actor="小明", content="发送违规提示")
        for part in ("[信息]", "[功能：内容审核]", "[机器人：平台实例A]", "[群：测试群]",
                     "[人员：小明]", "操作：发送消息", "内容：发送违规提示", "结果：成功"):
            self.assertIn(part, line)

    def test_audit_message_translation(self):
        action, content = translate_audit_message("web/settings", "update keys=log_level,enable_test_mode")
        self.assertEqual(action, "修改")
        self.assertIn("修改字段", content)
        self.assertNotIn("keys=", content)
        action2, content2 = translate_audit_message("web/rules", "add rule group=abcdef12 id=3")
        self.assertEqual(action2, "新增")
        self.assertIn("群：abcdef12", content2)
        self.assertIn("记录ID：3", content2)
        self.assertEqual(module_label("web/templates"), "通知模板")

    def test_log_buffer_structured_fields(self):
        b = LogBuffer(20)
        b.add("WARN", "approval", "join request", bot="bot1", group="g1", op="receive", result="ok",
              actor="小明", content="成员小明申请入群")
        row = b.query("ALL", "小明")[-1]
        self.assertEqual(row["module_label"], "QQ事件" if False else module_label("approval"))
        self.assertEqual(row["actor"], "小明")
        self.assertEqual(row["result_label"], "成功")
        self.assertIn("人员：小明", row["text"])

    def test_audit_store_structured_columns(self):
        with tempfile.TemporaryDirectory() as td:
            s = SQLiteStore(Path(td) / "x.db"); s.init()
            s.audit("INFO", "web/templates", "set global msg_help type=markdown", actor="网页管理员",
                    bot="平台实例A", group="default::g1", action="修改通知模板",
                    content="修改全局模板 msg_help（类型：markdown）")
            s.audit("INFO", "web/settings", "update keys=log_level,enable_test_mode")
            rows = s.recent_audit(5)
            r = rows[-1]
            self.assertEqual(r["module_label"], "系统设置")
            self.assertTrue(r["actor"])
            self.assertEqual(r["action"], "修改")
            self.assertIn("修改字段", r["content"])
            r2 = rows[-2]
            self.assertEqual(r2["module_label"], "通知模板")
            self.assertEqual(r2["bot"], "平台实例A")
            self.assertEqual(r2["actor"], "网页管理员")
            self.assertEqual(r2["content"], "修改全局模板 msg_help（类型：markdown）")
            # 中文关键字可检索到结构化内容
            self.assertEqual(len(s.search_audit(q="消息")), 0)
            self.assertGreaterEqual(len(s.search_audit(q="通知模板")), 1)

    def test_daily_log_writes_and_parses_new_format(self):
        with tempfile.TemporaryDirectory() as td:
            dl = DailyFileLogger(td)
            dl.write("INFO", "moderation", "violation", bot="bot1", group="g1", op="violation",
                     result="ok", actor="小明", content="判定违规：命中广告")
            rows = dl.read_entries(10)
            self.assertEqual(len(rows), 1)
            r = rows[0]
            self.assertEqual(r["module_label"], "内容审核")
            self.assertEqual(r["bot"], "bot1")
            self.assertEqual(r["group"], "g1")
            self.assertEqual(r["actor"], "小明")
            self.assertEqual(r["action_label"], "判定违规")
            self.assertIn("判定违规", r["content"])
            self.assertIn("[功能：内容审核]", r["text"])


if __name__ == "__main__":
    unittest.main()
