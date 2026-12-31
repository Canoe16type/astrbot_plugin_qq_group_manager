"""单元测试：极端输入/边界值。"""
import tempfile
import unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore
from core.backup import restore_sqlite
from core.evidence import EvidenceService
from core.dedup import DedupCache
from core.settings import validate_group_settings


class ExtremeTests(unittest.TestCase):
    def test_invalid_paths_and_inputs(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); store = SQLiteStore(root / "qgm2.sqlite3"); store.init()
            with self.assertRaises(ValueError): restore_sqlite(store, root / "backups", "../x.sqlite3")
            with self.assertRaises((ValueError, FileNotFoundError)): restore_sqlite(store, root / "backups", "qgm2-backup-x.sqlite3")
            ev = EvidenceService(store, root, max_bytes=10)
            with self.assertRaises(ValueError): ev.save("g1", b"x" * 11, "image/png")
            with self.assertRaises(ValueError): ev.save("g1", b"x", "image/svg+xml")
            with self.assertRaises(ValueError): validate_group_settings({"mute_minutes": -1})
            with self.assertRaises(ValueError): validate_group_settings({"audit_enabled": 1})

    def test_dedup_and_empty_members(self):
        d = DedupCache(maxsize=10, ttl=60)
        self.assertFalse(d.seen("a")); self.assertTrue(d.seen("a"))
        with tempfile.TemporaryDirectory() as tmp:
            store = SQLiteStore(Path(tmp) / "qgm2.sqlite3"); store.init()
            self.assertEqual(store.member_stats("missing"), {"active": 0, "left": 0, "total": 0})
            self.assertIsNone(store.get_member("missing", "u1"))


if __name__ == "__main__":
    unittest.main()
