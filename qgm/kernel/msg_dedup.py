"""入站消息去重：QQ 官方可能重复推送同一 msg_id。"""
from __future__ import annotations

import time


class MessageDedup:
    def __init__(self, ttl: int = 600, max_items: int = 2000):
        self.ttl = ttl
        self.max_items = max_items
        self._seen: dict[str, float] = {}

    def seen(self, key: str, ttl: int | None = None) -> bool:
        now = time.time()
        ttl = self.ttl if ttl is None else ttl
        if len(self._seen) > self.max_items:
            self._seen = {k: v for k, v in self._seen.items() if now - v < self.ttl}
        old = self._seen.get(key)
        if old is not None and now - old < ttl:
            return True
        self._seen[key] = now
        return False
