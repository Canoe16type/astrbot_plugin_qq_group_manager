"""单元测试：处罚申诉。"""
import tempfile
import unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore
from core.appeals import AppealService


class AppealTests(unittest.TestCase):
    def test_create_resolve(self):
        with tempfile.TemporaryDirectory() as d:
            store = SQLiteStore(Path(d) / "qgm2.sqlite3"); store.init(); svc = AppealService(store)
            aid = svc.create("g1", "u1", "误判", 1)
            self.assertEqual(len(svc.list("g1", "pending")), 1)
            self.assertTrue(svc.resolve(aid, "accepted", "admin"))
            self.assertFalse(svc.resolve(aid, "rejected", "admin"))
            row = svc.list("g1")[0]
            self.assertEqual(row["result"], "accepted"); self.assertEqual(row["status"], "resolved")
            pid = store.add_penalty("g1", "u1", "mute", reason="10min", verdict_id=2)
            aid2 = svc.create("g1", "u1", "误判2", 2)
            res = svc.resolve(aid2, "accepted", "admin")
            self.assertTrue(res["ok"]); self.assertEqual(res["penalty"]["id"], pid)
            self.assertEqual(len(store.list_penalties_by_verdict("g1", 2)), 1)
            class C:
                async def restrict_chat_setting(self, g, u, op="del"): self.called=(g,u,op); return {}
            aid3 = svc.create("g1", "u1", "误判3", 2)
            c = C(); r3 = __import__("asyncio").run(svc.resolve_and_revoke(aid3, "accepted", "admin", c))
            self.assertTrue(r3["revocation"]["ok"]); self.assertEqual(c.called[2], "del")
            self.assertEqual(store.get_penalty(pid)["status"], "revoked")


if __name__ == "__main__":
    unittest.main()
