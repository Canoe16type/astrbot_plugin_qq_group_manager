"""单元测试：入群审批。"""
import asyncio
import tempfile
import unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore
from core.approval import ApprovalService


class FakeClient:
    async def get_join_requests(self, group_id, limit=50):
        return {"requests": [{"member_openid": "u1", "username": "A", "verify_info": "hi", "risk_tips": "none"}]}
    async def approval_join_request(self, group_id, member_openid, approve=True, reject_reason=""):
        return {"ok": True}


class ApprovalTests(unittest.IsolatedAsyncioTestCase):
    async def test_refresh_and_actions(self):
        with tempfile.TemporaryDirectory() as d:
            store = SQLiteStore(Path(d) / "qgm2.sqlite3"); store.init()
            svc = ApprovalService(store, FakeClient())
            rows = await svc.refresh("g1")
            self.assertEqual(len(rows), 1); self.assertEqual(rows[0]["username"], "A")
            await svc.approve("g1", "u1")
            self.assertEqual(svc.pending("g1"), [])
            self.assertEqual(store.list_join_requests("g1", "approved")[0]["member_openid"], "u1")


if __name__ == "__main__":
    unittest.main()
