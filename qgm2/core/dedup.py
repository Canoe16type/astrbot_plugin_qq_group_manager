"""TTL dedup set for incoming events."""
from __future__ import annotations

from collections import OrderedDict
from threading import Lock
import time


class DedupCache:
    """类 DedupCache：dedup 模块的数据/业务对象。"""
    def __init__(self, maxsize: int = 5000, ttl: float = 300):
        self.maxsize = max(100, int(maxsize)); self.ttl = max(1, int(ttl))
        self._data: OrderedDict[str, float] = OrderedDict(); self._lock = Lock()

    def seen(self, key: str) -> bool:
        now = time.time()
        with self._lock:
            exp = self._data.get(key)
            if exp and exp > now:
                self._data.move_to_end(key); return True
            if exp: self._data.pop(key, None)
            self._data[key] = now + self.ttl
            self._data.move_to_end(key)
            while len(self._data) > self.maxsize:
                self._data.popitem(last=False)
            return False

    def clear(self) -> None:
        with self._lock: self._data.clear()
