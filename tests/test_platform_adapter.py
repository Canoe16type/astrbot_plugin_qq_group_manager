"""单元测试：平台适配与多实例。"""
import unittest
from _util import ROOT

try:
    import httpx
except Exception:
    httpx = None


class PlatformAdapterTests(unittest.TestCase):
    @unittest.skipIf(httpx is None, "httpx not installed in this test env")
    def test_get_qq_client_from_public_platform_config(self):
        from adapters.astrbot.platforms import get_qq_client

        class Platform:
            config = {"appid": "123", "secret": "s"}

        class Context:
            def get_platform_inst(self, pid):
                return Platform() if pid == "p1" else None

        c = get_qq_client(Context(), "p1")
        self.assertIsNotNone(c)
        self.assertEqual(c.appid, "123")
        self.assertIsNone(get_qq_client(Context(), "missing"))

    @unittest.skipIf(httpx is None, "httpx not installed in this test env")
    def test_missing_credentials_returns_none(self):
        from adapters.astrbot.platforms import get_qq_client

        class Platform:
            config = {}

        class Context:
            def get_platform_inst(self, pid):
                return Platform()

        self.assertIsNone(get_qq_client(Context(), "p1"))


if __name__ == "__main__":
    unittest.main()
