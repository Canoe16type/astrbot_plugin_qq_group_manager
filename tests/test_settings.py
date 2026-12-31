"""单元测试：settings 相关测试。"""
import unittest
from _util import QGM2
from core.settings import validate_group_settings, validate_global_settings


class SettingsValidationTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(validate_group_settings({"audit_enabled": True, "mute_minutes": 10, "keywords": ["广告"]})["mute_minutes"], 10)
        self.assertEqual(validate_global_settings({"log_level": "INFO", "default_model": "m1", "auto_backup": True})["log_level"], "INFO")

    def test_invalid(self):
        for bad in [{"unknown": 1}, {"audit_enabled": "yes"}, {"mute_minutes": 0}, {"moderation_action": "boom"}, {"keywords": [1]}]:
            with self.assertRaises(ValueError): validate_group_settings(bad)
        with self.assertRaises(ValueError): validate_global_settings({"log_level": "TRACE"})


if __name__ == "__main__":
    unittest.main()
