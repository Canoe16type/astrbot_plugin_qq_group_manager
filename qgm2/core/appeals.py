"""Appeal records (no automatic punishment reversal)."""
from __future__ import annotations


class AppealService:
    """类 AppealService：appeals 模块的数据/业务对象。"""
    def __init__(self, store):
        self.store = store

    def create(self, group_id: str, user_id: str, reason: str, verdict_id: int = 0) -> int:
        return self.store.create_appeal(group_id, user_id, reason, verdict_id)

    def list(self, group_id: str = "", status: str = ""):
        return self.store.list_appeals(group_id, status)

    def resolve(self, appeal_id: int, result: str, resolved_by: str = ""):
        appeal = self.store.get_appeal(appeal_id)
        if not appeal or appeal.get("status") != "pending":
            return False
        if result not in ("accepted", "rejected"):
            return False
        if not self.store.resolve_appeal(appeal_id, result, resolved_by):
            return False
        penalty = None
        if result == "accepted" and int(appeal.get("verdict_id") or 0):
            penalty = self.store.get_penalty_by_verdict(appeal.get("group_id", ""), int(appeal.get("verdict_id") or 0))
        return {"ok": True, "appeal": self.store.get_appeal(appeal_id), "penalty": penalty}


    async def resolve_and_revoke(self, appeal_id: int, result: str, resolved_by: str, client):
        """Resolve appeal and, for accepted mute penalties, perform QQ unmute first."""
        resolved = self.resolve(appeal_id, result, resolved_by)
        if not resolved:
            return resolved
        penalty = resolved.get("penalty")
        out = {"ok": True, "appeal": resolved["appeal"], "penalty": penalty, "revocation": {"attempted": False}}
        if result != "accepted" or not penalty:
            return out
        action = str(penalty.get("action_type") or "")
        if penalty.get("status") != "active":
            out["revocation"] = {"attempted": False, "ok": False, "reason": "already_revoked"}
            return out
        # 复核通过（原判有误/判定无违规）：取消处罚记录状态
        if action == "mute":
            if client is not None:
                out["revocation"]["attempted"] = True
                try:
                    await client.restrict_chat_setting(str(penalty.get("group_id") or ""), str(penalty.get("user_id") or ""), op="del")
                except Exception as exc:
                    out["revocation"]["unmute_error"] = type(exc).__name__
            else:
                out["revocation"]["unmute_skipped"] = "client_unavailable"
            marked = self.store.mark_penalty_revoked(int(penalty["id"]), resolved_by, f"appeal:{appeal_id}")
            out["revocation"]["ok"] = bool(marked)
            out["revocation"]["reason"] = "unmuted" if out["revocation"]["attempted"] and "unmute_error" not in out["revocation"] else "revoked_state_only"
        else:
            # recall / warn / kick 等不可逆动作无法回滚平台侧，但处罚记录应标记为已撤销，不再计入前科
            marked = self.store.mark_penalty_revoked(int(penalty["id"]), resolved_by, f"appeal:{appeal_id}")
            out["revocation"] = {"attempted": False, "ok": bool(marked), "reason": "irreversible_action_revoked_record"}
        out["penalty"] = self.store.get_penalty(int(penalty["id"]))
        return out
