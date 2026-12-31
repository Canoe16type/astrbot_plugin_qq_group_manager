"""单元测试：verdict media 相关测试。"""
import tempfile, unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore


class VerdictMediaTests(unittest.TestCase):
    def test_media_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            s = SQLiteStore(Path(d) / "qgm2.sqlite3"); s.init()
            vid = s.record_verdict("g1", "normal", user_id="u1", source="keyword", matched=["a"], text_hash="h", reason="r", action="dry_run")
            self.assertTrue(s.set_verdict_media(vid, {"image": 2, "file_text": True}))
            r = s.get_verdict(vid)
            self.assertEqual(r["media"]["image"], 2); self.assertTrue(r["media"]["file_text"])


if __name__ == "__main__":
    unittest.main()
