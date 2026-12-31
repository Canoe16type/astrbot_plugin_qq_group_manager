"""Member registry core (username and group_nickname are independent fields)."""
from __future__ import annotations


class MemberService:
    """类 MemberService：members 模块的数据/业务对象。"""
    def __init__(self, store):
        self.store = store
        self._touch_cache: dict[tuple[str, str], tuple[float, str, str]] = {}
        self._observe_cache: dict[tuple[str, str], tuple[float, str, str, str, bool]] = {}

    def seen(self, group_id: str, openid: str, username: str = "", group_nickname: str = "", avatar: str = "") -> None:
        if not group_id or not openid:
            return
        import time
        key = (str(group_id), str(openid)); uname = str(username or "").strip()[:80]; gnick = str(group_nickname or "").strip()[:80]
        now = time.monotonic(); hit = self._touch_cache.get(key)
        if hit and now - hit[0] < 60 and hit[1] == uname and hit[2] == gnick:
            return
        # Never use group_nickname as username or vice versa.
        self.store.upsert_member_seen(group_id, openid, username, group_nickname, avatar)
        self._touch_cache[key] = (now, uname, gnick)

    def observe(self, group_id: str, openid: str, username: str = "", group_nickname: str = "", avatar: str = ""):
        """Return previous member state while recording the current sighting; 60s memory cache."""
        if not group_id or not openid:
            return None
        import time
        key = (str(group_id), str(openid)); uname = str(username or "").strip()[:80]; gnick = str(group_nickname or "").strip()[:80]
        now = time.monotonic(); hit = self._observe_cache.get(key)
        if hit and now - hit[0] < 60 and hit[1] == uname and hit[2] == gnick:
            return {"status": hit[3]} if hit[4] else None
        prev = self.store.get_member(group_id, openid)
        self.store.upsert_member_seen(group_id, openid, username, group_nickname, avatar)
        self._observe_cache[key] = (now, uname, gnick, "active", True)
        self._touch_cache[key] = (now, uname, gnick)
        return prev

    def mark_left(self, group_id: str, openid: str) -> bool:
        key = (str(group_id), str(openid))
        self._touch_cache.pop(key, None); self._observe_cache.pop(key, None)
        return self.store.mark_member_left(group_id, openid)

    def list(self, group_id: str, query: str = "", status: str = "", limit: int = 50, offset: int = 0):
        return self.store.list_members(group_id, query, status, limit, offset)

    def stats(self, group_id: str) -> dict:
        return self.store.member_stats(group_id)
