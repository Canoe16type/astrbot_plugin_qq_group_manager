import tempfile
import unittest
from pathlib import Path

from qgm.features.audit.attachments import extract_voices


class _Meta:
    id = "fake-stt"


class _Prov:
    def meta(self):
        return _Meta()

    async def get_text(self, url):
        return "你好"


class _Ctx:
    def get_all_stt_providers(self):
        return [_Prov()]

    async def get_using_stt_provider_async(self, umo):
        return _Prov()


class _Event:
    unified_msg_origin = "test"
    def get_platform_id(self):
        return "qq_official"
    def get_group_id(self):
        return "g"


class _Log:
    def info(self, *a, **k): pass
    def warning(self, *a, **k): pass


class _Host:
    context = _Ctx()
    logger = _Log()
    def _ctx(self, *a, **k): return ""
    def _stt_provider_id(self): return "fake-stt"


class VoiceRuntimeTest(unittest.IsolatedAsyncioTestCase):
    async def test_local_voice_reaches_stt_and_returns_text(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.wav"
            p.write_bytes(b"RIFFfake")
            out = await extract_voices(_Host(), [{"url": str(p), "duration": 1}], _Event(), 60, "g")
        self.assertEqual(out[0]["status"], "transcribed")
        self.assertEqual(out[0]["text"], "你好")


if __name__ == "__main__":
    unittest.main()
