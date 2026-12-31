"""Small async concurrency gate."""
from __future__ import annotations
import asyncio


class AsyncGate:
    """类 AsyncGate：concurrency 模块的数据/业务对象。"""
    def __init__(self, max_concurrent: int = 2):
        self.max_concurrent = max(1, int(max_concurrent))
        self._sem = asyncio.Semaphore(self.max_concurrent)
        self.active = 0
        self.peak = 0

    async def __aenter__(self):
        await self._sem.acquire(); self.active += 1; self.peak = max(self.peak, self.active); return self

    async def __aexit__(self, exc_type, exc, tb):
        self.active = max(0, self.active - 1); self._sem.release()
