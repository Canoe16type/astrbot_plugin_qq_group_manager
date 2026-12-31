"""单元测试：members 相关测试。"""
import tempfile
import unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore
from core.members import MemberService


class MemberTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.store.init()
        self.svc = MemberService(self.store)

    def tearDown(self):
        self.tmp.cleanup()

    def test_username_and_group_nickname_stay_separate(self):
        self.svc.seen("g1", "u1", username="QQ名", group_nickname="群名片")
        r = self.store.get_member("g1", "u1")
        self.assertEqual(r["username"], "QQ名"); self.assertEqual(r["group_nickname"], "群名片")
        self.svc.seen("g1", "u1", username="", group_nickname="新群名片")
        r = self.store.get_member("g1", "u1")
        self.assertEqual(r["username"], "QQ名"); self.assertEqual(r["group_nickname"], "新群名片")
        self.assertTrue(self.svc.mark_left("g1", "u1")); self.svc.seen("g1", "u1")
        r = self.store.get_member("g1", "u1")
        self.assertEqual(r["join_count"], 2); self.assertEqual(r["leave_count"], 1)
        prev = self.svc.observe("g1", "u2", "N2")
        self.assertIsNone(prev)
        self.assertEqual(self.svc.observe("g1", "u2", "N2")["status"], "active")
        self.assertTrue(self.svc.mark_left("g1", "u2"))
        self.assertEqual(self.svc.observe("g1", "u2", "N2")["status"], "left")

    def test_list_search_stats_clear_left(self):
        self.svc.seen("g1", "u1", username="Alice")
        self.svc.seen("g1", "u2", username="Bob")
        self.svc.mark_left("g1", "u2")
        self.assertEqual(self.svc.stats("g1"), {"active": 1, "left": 1, "total": 2})
        self.assertEqual(len(self.svc.list("g1", "Alic")), 1)
        self.assertEqual(self.store.clear_left_members("g1"), 1)
        self.assertEqual(self.store.member_stats("g1")["left"], 0)


if __name__ == "__main__":
    unittest.main()
