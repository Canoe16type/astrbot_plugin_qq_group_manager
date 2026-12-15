import unittest
from unittest.mock import patch

from qgm.features.audit.pipeline import enrich_media


class _Host:
    logger = None


class VoicePipelineIntegrationTest(unittest.IsolatedAsyncioTestCase):
    async def test_voice_transcript_enters_review_text(self):
        async def fake_voices(host, voices, event, max_seconds, group):
            return [{"status": "transcribed", "chars": 2, "text": "你好"}]

        rep = {"text": "", "voices": [{"url": "file:///a.wav"}], "files": []}
        with patch("qgm.features.audit.pipeline.attachments.extract_voices", fake_voices):
            out = await enrich_media(_Host(), rep, object(), {"enable_voice_text": True}, "g")
        self.assertEqual(out["text"], "你好")
        self.assertEqual(out["media"][0]["status"], "transcribed")

    async def test_disabled_voice_does_nothing(self):
        rep = {"text": "", "voices": [{"url": "file:///a.wav"}], "files": []}
        out = await enrich_media(_Host(), rep, object(), {"enable_voice_text": False}, "g")
        self.assertEqual(out["text"], "")


if __name__ == "__main__":
    unittest.main()
