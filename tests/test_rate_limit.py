"""单元测试：rate limit 相关测试。"""
import unittest
from _util import QGM2
from core.rate_limit import MessageRateLimiter


class RateLimitTests(unittest.TestCase):
    def test_passive_limit(self):
        r = MessageRateLimiter(passive_max=5)
        for _ in range(5):
            self.assertTrue(r.allow_passive("g1", "m1"))
        self.assertFalse(r.allow_passive("g1", "m1"))
        self.assertTrue(r.allow_passive("g1", "m2"))
        self.assertTrue(r.allow_passive("g2", "m1"))

    def test_active_limit(self):
        r = MessageRateLimiter(active_per_minute=2, active_per_day=10)
        self.assertTrue(r.allow_active("g1"))
        self.assertTrue(r.allow_active("g1"))
        self.assertFalse(r.allow_active("g1"))


if __name__ == "__main__":
    unittest.main()
