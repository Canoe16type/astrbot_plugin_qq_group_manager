"""单元测试：网络安全（SSRF/URL 校验）。"""
import unittest
from _util import QGM2
from core.netguard import is_safe_url


class NetGuardTests(unittest.TestCase):
    def test_schemes(self):
        self.assertFalse(is_safe_url("file:///etc/passwd"))
        self.assertFalse(is_safe_url("ftp://example.com/x"))
        self.assertFalse(is_safe_url("http://8.8.8.8/x"))
        self.assertTrue(is_safe_url("https://8.8.8.8/x"))
        self.assertTrue(is_safe_url("http://8.8.8.8/x", allow_http=True))

    def test_private_and_credentials(self):
        for u in ["https://127.0.0.1/x", "https://10.0.0.1/x", "https://169.254.169.254/latest",
                  "https://[::1]/x", "https://user:pass@example.com/x", "https://localhost/x", "https://0.0.0.0/x"]:
            self.assertFalse(is_safe_url(u), u)


if __name__ == "__main__":
    unittest.main()
