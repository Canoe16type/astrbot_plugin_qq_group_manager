"""In-process message rate guards for QQ passive/active replies."""
from __future__ import annotations

from collections import deque
from threading import Lock
import time


class MessageRateLimiter:
    """类 MessageRateLimiter：rate_limit 模块的数据/业务对象。"""
    def __init__(self, passive_max: int = 5, active_per_minute: int = 20, active_per_day: int = 1000):
        self.passive_max = max(1, int(passive_max))
        self.active_per_minute = max(1, int(active_per_minute))
        self.active_per_day = max(1, int(active_per_day))
        self._passive: dict[tuple[str, str], int] = {}
        self._active: dict[str, deque[float]] = {}
        self._lock = Lock()

    def allow_passive(self, group_id: str, msg_id: str, count: int = 1) -> bool:
        if not msg_id:
            return True
        key = (str(group_id), str(msg_id))
        with self._lock:
            used = self._passive.get(key, 0)
            if used + count > self.passive_max:
                return False
            self._passive[key] = used + count
            if len(self._passive) > 5000:
                for _k in list(self._passive)[:1000]:
                    self._passive.pop(_k, None)
            return True

    def allow_active(self, group_id: str, count: int = 1) -> bool:
        now = time.time(); key = str(group_id)
        with self._lock:
            if len(self._active) > 1000:
                for _k in list(self._active):
                    _q = self._active.get(_k)
                    if not _q or now - _q[-1] >= 86400:
                        self._active.pop(_k, None)
            q = self._active.setdefault(key, deque())
            while q and now - q[0] >= 86400:
                q.popleft()
            last_min = sum(1 for t in q if now - t < 60)
            if len(q) + count > self.active_per_day or last_min + count > self.active_per_minute:
                return False
            for _ in range(count):
                q.append(now)
            return True

    def clear(self) -> None:
        with self._lock:
            self._passive.clear(); self._active.clear()
