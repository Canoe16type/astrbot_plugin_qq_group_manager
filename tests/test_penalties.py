"""单元测试：处罚记录与撤销。"""
import tempfile
import unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore
from core.penalties import PenaltyService


class PenaltyTests(unittest.TestCase):
    def test_record_and_revoke(self):
        with tempfile.TemporaryDirectory() as d:
            store = SQLiteStore(Path(d) / "qgm2.sqlite3"); store.init(); svc = PenaltyService(store)
            pid = svc.record("g1", "u1", "mute", reason="10min")
            self.assertEqual(svc.list("g1", "active")[0]["action_type"], "mute")
            self.assertTrue(svc.mark_revoked(pid, "admin", "误判"))
            self.assertFalse(svc.mark_revoked(pid, "admin", "重复"))
            self.assertEqual(svc.list("g1")[0]["status"], "revoked")

    def test_invalid_action(self):
        with tempfile.TemporaryDirectory() as d:
            store = SQLiteStore(Path(d) / "qgm2.sqlite3"); store.init(); svc = PenaltyService(store)
            with self.assertRaises(ValueError): svc.record("g1", "u1", "delete")


if __name__ == "__main__":
    unittest.main()
