"""单元测试：群规添加命令解析。"""
import unittest, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.core.common import parse_rule_add


class RuleAddParseTests(unittest.TestCase):
    def test_screenshot_case(self):
        r = parse_rule_add("刷屏 | 连续刷无意义内容 | 10分钟")
        self.assertEqual(r[0], "刷屏：连续刷无意义内容")
        self.assertEqual(r[1], "normal")
        self.assertEqual(r[2], 10)

    def test_fullwidth_pipe_and_units(self):
        r = parse_rule_add("刷屏｜连续刷无意义内容｜1小时")
        self.assertEqual((r[0], r[2]), ("刷屏：连续刷无意义内容", 60))
        r2 = parse_rule_add("刷屏｜连续刷无意义内容｜10m")
        self.assertEqual(r2[2], 10)
        r3 = parse_rule_add("刷屏 连续刷无意义内容 10分钟")
        self.assertEqual((r3[0], r3[2]), ("刷屏 连续刷无意义内容", 10))

    def test_omit_duration_defaults_1h_and_bad_duration(self):
        r = parse_rule_add("引人不适 | 对他人发表不当言论")
        self.assertEqual((r[0], r[2]), ("引人不适：对他人发表不当言论", 60))
        self.assertIsNone(parse_rule_add("刷屏 | 说明 | abc"))

    def test_severity_optional(self):
        r = parse_rule_add("刷屏 | 连续刷屏 | high | 10分钟")
        self.assertEqual((r[1], r[2]), ("high", 10))


if __name__ == "__main__":
    unittest.main()
