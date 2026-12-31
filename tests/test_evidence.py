"""单元测试：evidence 相关测试。"""
import tempfile
import unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore
from core.evidence import EvidenceService


class EvidenceTests(unittest.TestCase):
    def test_save_validate_and_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); store = SQLiteStore(root / "qgm2.sqlite3"); store.init()
            svc = EvidenceService(store, root, max_bytes=100, keep_days=1)
            r = svc.save("g1", b"\x89PNGdata", "image/png")
            self.assertTrue((root / "evidence" / r["rel_path"]).exists())
            self.assertEqual(store.evidence_stats()["files"], 1)
            with self.assertRaises(ValueError): svc.save("g1", b"<svg>", "image/svg+xml")
            with self.assertRaises(ValueError): svc.save("g1", b"x" * 101, "image/png")
            with store._connect() as conn:
                conn.execute("UPDATE evidence SET created_at=0"); conn.commit()
            res = svc.cleanup(); self.assertEqual(res["removed"], 1)
            self.assertEqual(store.evidence_stats()["files"], 0)


if __name__ == "__main__":
    unittest.main()
