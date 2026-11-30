import unittest
from types import SimpleNamespace

from qgm.features.templates import modules


class _Host:
    def _platform_appid(self, pid):
        return "app" if pid == "qq" else ""

    def _at_tag(self, openid):
        return f"<@{openid}>" if openid else ""

    def _official_avatar_url(self, event, openid):
        return ""


class _Event:
    def get_platform_id(self):
        return "qq"

    def get_sender_id(self):
        return "u12345678"

    def get_sender_name(self):
        return "小明"


class ModulesTest(unittest.TestCase):
    def test_at_and_avatar(self):
        h = _Host()
        out = modules.expand_msg_modules(h, "{at} {avatar:40}", _Event(), "markdown")
        self.assertIn("<@u12345678>", out)
        self.assertIn("![avatar #40px #40px]", out)

    def test_plain_text_drops_avatar(self):
        h = _Host()
        out = modules.expand_msg_modules(h, "hi {avatar}", _Event(), "text")
        self.assertEqual(out, "hi ")


if __name__ == "__main__":
    unittest.main()
