import unittest

from qgm.kernel.timefmt import fmt_rfc3339, fmt_ts, set_active_timezone


class TimefmtTest(unittest.TestCase):
    def tearDown(self):
        set_active_timezone("Asia/Shanghai")

    def test_fmt_ts_uses_active_timezone(self):
        set_active_timezone("Asia/Shanghai")
        self.assertEqual(fmt_ts(0), "1970-01-01 08:00")
        set_active_timezone("UTC")
        self.assertEqual(fmt_ts(0), "1970-01-01 00:00")

    def test_fmt_rfc3339_uses_active_timezone(self):
        set_active_timezone("UTC")
        self.assertEqual(fmt_rfc3339("1970-01-01T08:00:00+08:00"), "1970-01-01 00:00")


if __name__ == "__main__":
    unittest.main()
