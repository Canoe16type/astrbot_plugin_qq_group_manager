"""单元测试：媒体下载与重定向安全。"""
import asyncio, unittest
from _util import QGM2
from core.media_download import download_media


class MediaDownloadTests(unittest.IsolatedAsyncioTestCase):
    async def test_rejects_unsafe_urls(self):
        for u in ["file:///etc/passwd", "http://example.com/x", "https://127.0.0.1/x", "https://169.254.169.254/x"]:
            with self.assertRaises(ValueError): await download_media(u)
        with self.assertRaises(ValueError): await download_media("https://example.com", max_bytes=0)


if __name__ == "__main__":
    unittest.main()
