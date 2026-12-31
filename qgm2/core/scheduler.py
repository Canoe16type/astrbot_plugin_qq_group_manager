"""Single background cleanup scheduler (stdlib asyncio)."""
from __future__ import annotations

import asyncio


class CleanupScheduler:
    """类 CleanupScheduler：scheduler 模块的数据/业务对象。"""
    def __init__(self, interval_seconds: int, task_fn):
        self.interval = max(30, int(interval_seconds))
        self.task_fn = task_fn
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self.runs = 0
        self.errors = 0

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop.clear()
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def run_once(self) -> None:
        try:
            res = self.task_fn()
            if asyncio.iscoroutine(res):
                await res
            self.runs += 1
        except Exception:
            self.errors += 1

    async def _loop(self) -> None:
        while not self._stop.is_set():
            await self.run_once()
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.interval)
            except asyncio.TimeoutError:
                continue
