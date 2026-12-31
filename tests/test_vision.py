"""单元测试：图片视觉审核。"""
import unittest
from _util import QGM2
from core.vision import normalize_vision_result


class VisionTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(normalize_vision_result('{"result":"violation","reason":"广告"}')["result"], "violation")
        self.assertEqual(normalize_vision_result('x {"result":"normal"} y')["result"], "normal")
        with self.assertRaises(ValueError): normalize_vision_result("no json")
        with self.assertRaises(ValueError): normalize_vision_result('{"result":"bad"}')


if __name__ == "__main__":
    unittest.main()
