"""单元测试：媒体文本采集（语音/文件）。"""
import unittest
from types import SimpleNamespace
from _util import QGM2
from core.media_ingest import collect_media_text


class MediaIngestTests(unittest.IsolatedAsyncioTestCase):
    async def test_file_text_collect(self):
        async def dl(url, max_bytes=0): return (b"hello", "text/plain")
        att = SimpleNamespace(kind="file", url="https://x/a.txt", name="a.txt")
        self.assertEqual(await collect_media_text([att], enable_file_text=False, downloader=dl), "")
        self.assertEqual(await collect_media_text([att], enable_file_text=True, downloader=dl), "hello")
        voice = SimpleNamespace(kind="voice", asr_text="语音内容")
        self.assertEqual(await collect_media_text([voice], enable_voice_text=False), "")
        self.assertEqual(await collect_media_text([voice], enable_voice_text=True), "语音内容")
        voice2 = SimpleNamespace(kind="voice", asr_text="", url="https://v.example/x.wav")
        async def stt(url): return "转写内容"
        self.assertEqual(await collect_media_text([voice2], enable_voice_text=True, stt_fn=stt), "转写内容")
        async def bad(url): raise RuntimeError("x")
        self.assertEqual(await collect_media_text([voice2], enable_voice_text=True, stt_fn=bad), "")


if __name__ == "__main__":
    unittest.main()
