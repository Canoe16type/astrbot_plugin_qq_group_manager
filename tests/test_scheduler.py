"""单元测试：scheduler 相关测试。"""
import asyncio
import unittest
from _util import QGM2
from core.scheduler import CleanupScheduler


class SchedulerTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_once_and_stop(self):
        calls = []
        def fn(): calls.append(1); return {"ok": True}
        s = CleanupScheduler(30, fn)
        await s.run_once()
        self.assertEqual(s.runs, 1); self.assertEqual(len(calls), 1)
        s.start(); await asyncio.sleep(0.05); await s.stop()
        self.assertGreaterEqual(s.runs, 1)

    async def test_error_counted_not_raise(self):
        def bad(): raise RuntimeError("x")
        s = CleanupScheduler(30, bad)
        await s.run_once()
        self.assertEqual(s.errors, 1); self.assertEqual(s.runs, 0)


if __name__ == "__main__":
    unittest.main()
