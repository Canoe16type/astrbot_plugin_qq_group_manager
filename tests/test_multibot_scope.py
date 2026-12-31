"""单元测试：多机器人与作用域。"""
import tempfile, unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore
from core.scope import make_scope, split_scope


class MultiBotScopeTests(unittest.TestCase):
    def test_same_group_two_bots_isolated(self):
        with tempfile.TemporaryDirectory() as d:
            s = SQLiteStore(Path(d) / "q.sqlite3"); s.init()
            a = make_scope("bot_a", "g1"); b = make_scope("bot_b", "g1")
            s.ensure_group("g1", platform_id="bot_a"); s.ensure_group("g1", platform_id="bot_b")
            gs = s.list_groups(); self.assertEqual(len(gs), 2)
            self.assertEqual({g["group_id"] for g in gs}, {a, b})
            self.assertEqual(split_scope(a), ("bot_a", "g1"))
            s.set_group_setting(a, "audit_enabled", True)
            s.set_group_setting(b, "audit_enabled", False)
            self.assertTrue(s.get_group_setting(a, "audit_enabled"))
            self.assertFalse(s.get_group_setting(b, "audit_enabled"))
            s.upsert_member_seen(a, "u1", "A"); s.upsert_member_seen(b, "u1", "B")
            self.assertEqual(s.get_member(a, "u1")["username"], "A")
            self.assertEqual(s.get_member(b, "u1")["username"], "B")


if __name__ == "__main__":
    unittest.main()
