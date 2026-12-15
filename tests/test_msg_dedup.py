import time
import unittest

from qgm.kernel.msg_dedup import MessageDedup


class MsgDedupTest(unittest.TestCase):
    def test_same_content_within_window_is_duplicate(self):
        d = MessageDedup()
        key = "g|u|text|media"
        self.assertFalse(d.seen(key, ttl=5))
        self.assertTrue(d.seen(key, ttl=5))

    def test_different_content_is_not_duplicate(self):
        d = MessageDedup()
        self.assertFalse(d.seen("a", ttl=5))
        self.assertFalse(d.seen("b", ttl=5))

    def test_expired_content_is_not_duplicate(self):
        d = MessageDedup()
        self.assertFalse(d.seen("a", ttl=0))
        time.sleep(0.01)
        self.assertFalse(d.seen("a", ttl=0))


if __name__ == "__main__":
    unittest.main()
