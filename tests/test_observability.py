"""单元测试：可观测性/日志。"""
import unittest
from _util import QGM2
from core.observability import LogBuffer, sanitize_log_message


class ObservabilityTests(unittest.TestCase):
    def test_sanitize(self):
        s = sanitize_log_message("GET https://a.com/x?token=secret openid " + "A" * 32)
        self.assertIn("?[redacted]", s)
        self.assertNotIn("secret", s)
        self.assertNotIn("A" * 32, s)

    def test_buffer_filter_and_limit(self):
        b = LogBuffer(maxlen=10)
        b.add("INFO", "audit", "ok")
        b.add("WARN", "model", "fallback")
        self.assertEqual(b.query("ALL")[-1]["module"], "model")
        self.assertEqual(len(b.query("WARN")), 1)
        self.assertEqual(len(b.query("ALL", "audit")), 1)
        self.assertEqual(b.stats()["size"], 2)
        self.assertEqual(b.clear(), 2)


if __name__ == "__main__":
    unittest.main()
