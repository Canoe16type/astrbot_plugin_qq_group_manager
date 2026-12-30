"""Appeal records (no automatic punishment reversal)."""
from __future__ import annotations


class AppealService:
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
        if action != "mute":
            out["revocation"] = {"attempted": False, "ok": False, "reason": "irreversible_action"}
            return out
        if penalty.get("status") != "active":
            out["revocation"] = {"attempted": False, "ok": False, "reason": "already_revoked"}
            return out
        if client is None:
            out["revocation"] = {"attempted": False, "ok": False, "reason": "client_unavailable"}
            return out
        out["revocation"]["attempted"] = True
        try:
            await client.restrict_chat_setting(str(penalty.get("group_id") or ""), str(penalty.get("user_id") or ""), op="del")
            marked = self.store.mark_penalty_revoked(int(penalty["id"]), resolved_by, f"appeal:{appeal_id}")
            out["revocation"] = {"attempted": True, "ok": bool(marked)}
            out["penalty"] = self.store.get_penalty(int(penalty["id"]))
        except Exception as exc:
            out["revocation"] = {"attempted": True, "ok": False, "error": type(exc).__name__}
        return out
