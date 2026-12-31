"""单元测试：禁言时长解析。"""
import unittest, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.core.common import parse_minutes


class MuteDurationTests(unittest.TestCase):
    def test_parse_units(self):
        self.assertEqual(parse_minutes("1分钟"), 1)
        self.assertEqual(parse_minutes("1m"), 1)
        self.assertEqual(parse_minutes("60s"), 1)
        self.assertEqual(parse_minutes("30秒"), 1)
        self.assertEqual(parse_minutes("2小时"), 120)
        self.assertEqual(parse_minutes("1.5h"), 90)
        self.assertEqual(parse_minutes("120"), 120)
        self.assertEqual(parse_minutes(5), 5)
    def test_invalid(self):
        self.assertIsNone(parse_minutes("abc"))
        self.assertIsNone(parse_minutes("1分钟abc"))


if __name__ == "__main__":
    unittest.main()
