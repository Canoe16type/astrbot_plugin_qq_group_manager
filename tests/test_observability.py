import logging
import unittest

from qgm.kernel import observability as obs


class _Log(logging.Logger):
    def __init__(self):
        super().__init__("test")
        self.lines = []

    def log(self, level, msg, *args, **kwargs):
        self.lines.append((level, msg % args if args else msg))


class ObservabilityTest(unittest.TestCase):
    def test_mask_and_event(self):
        self.assertEqual(obs.mask_id("1234567890abcdef"), "123456…cdef")
        log = _Log()
        obs.info(log, "测试", "动作", group="g1", openid="1234567890abcdef")
        self.assertEqual(log.lines[0][0], logging.INFO)
        self.assertIn("[测试][动作]", log.lines[0][1])
        self.assertIn("group=g1", log.lines[0][1])
        self.assertNotIn("1234567890abcdef", log.lines[0][1])


if __name__ == "__main__":
    unittest.main()
