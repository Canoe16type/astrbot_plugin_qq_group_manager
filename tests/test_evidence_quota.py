"""单元测试：证据配额与清理。"""
import tempfile, unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore
from core.evidence import EvidenceService


class EvidenceQuotaTests(unittest.TestCase):
    def test_quota_evicts_oldest(self):
        with tempfile.TemporaryDirectory() as d:
            store = SQLiteStore(Path(d) / "q.sqlite3"); store.init()
            ev = EvidenceService(store, Path(d), max_bytes=100, quota_bytes=100)
            a = ev.save("g1", b"a" * 60, "image/png")
            b = ev.save("g1", b"b" * 60, "image/png")
            self.assertTrue(a["rel_path"] != b["rel_path"])
            rows = store.evidence_stats()
            self.assertLessEqual(int(rows.get("total_bytes") or rows.get("bytes") or 0), 100)
            with self.assertRaises(ValueError): ev.save("g1", b"c" * 101, "image/png")


if __name__ == "__main__":
    unittest.main()
