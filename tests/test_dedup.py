"""单元测试：dedup 相关测试。"""
import unittest
from _util import QGM2
from core.dedup import DedupCache


class DedupTests(unittest.TestCase):
    def test_seen_and_ttl(self):
        c = DedupCache(maxsize=10, ttl=60)
        self.assertFalse(c.seen("g:m1"))
        self.assertTrue(c.seen("g:m1"))
        self.assertFalse(c.seen("g:m2"))


if __name__ == "__main__":
    unittest.main()
