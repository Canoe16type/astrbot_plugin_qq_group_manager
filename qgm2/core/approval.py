"""Approval service using QQ join request list and actions."""
from __future__ import annotations


class ApprovalService:
    """类 ApprovalService：approval 模块的数据/业务对象。"""
    def __init__(self, store, client=None):
        self.store = store
        self.client = client

    async def refresh(self, group_id: str) -> list[dict]:
        if self.client is None:
            raise RuntimeError("QQ client unavailable")
        data = await self.client.get_join_requests(group_id, limit=50)
        rows = data.get("requests") or data.get("list") or []
        self.store.save_join_requests(group_id, rows)
        return self.store.list_join_requests(group_id, "pending")

    def pending(self, group_id: str) -> list[dict]:
        return self.store.list_join_requests(group_id, "pending")

    async def approve(self, group_id: str, member_openid: str) -> dict:
        if self.client is None: raise RuntimeError("QQ client unavailable")
        res = await self.client.approval_join_request(group_id, member_openid, approve=True)
        self.store.set_join_request_status(group_id, member_openid, "approved")
        return res

    async def reject(self, group_id: str, member_openid: str, reason: str = "") -> dict:
        if self.client is None: raise RuntimeError("QQ client unavailable")
        res = await self.client.approval_join_request(group_id, member_openid, approve=False, reject_reason=reason)
        self.store.set_join_request_status(group_id, member_openid, "rejected")
        return res
