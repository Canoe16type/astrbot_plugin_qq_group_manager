"""Penalty records; revocation only for truly reversible actions."""
from __future__ import annotations


class PenaltyService:
    """类 PenaltyService：penalties 模块的数据/业务对象。"""
    def __init__(self, store):
        self.store = store

    def record(self, group_id: str, user_id: str, action_type: str, target_id: str = "", reason: str = "", verdict_id: int = 0) -> int:
        return self.store.add_penalty(group_id, user_id, action_type, target_id, reason, verdict_id)

    def list(self, group_id: str = "", status: str = ""):
        return self.store.list_penalties(group_id, status)

    def mark_revoked(self, penalty_id: int, revoked_by: str = "", reason: str = "") -> bool:
        return self.store.mark_penalty_revoked(penalty_id, revoked_by, reason)
