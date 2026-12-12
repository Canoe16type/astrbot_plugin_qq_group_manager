"""消息图片 URL 安全过滤。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent))

from plugins.astrbot_plugin_qq_group_manager.qgm.features.audit.media import is_safe_media_url


class MediaUrlGuardTest(unittest.TestCase):
    def test_public_https_allowed(self):
        self.assertTrue(is_safe_media_url("https://img.qq.com/a.png"))

    def test_loopback_private_and_localhost_rejected(self):
        for url in (
            "http://127.0.0.1/a.png",
            "http://10.0.0.1/a.png",
            "http://192.168.1.2/a.png",
            "http://169.254.169.254/latest/meta-data",
            "http://localhost/a.png",
        ):
            self.assertFalse(is_safe_media_url(url), url)

    def test_non_http_scheme_rejected(self):
        self.assertFalse(is_safe_media_url("ftp://img.qq.com/a.png"))


if __name__ == "__main__":
    unittest.main()
