"""单元测试：并发与限流。"""
import asyncio
import unittest
from _util import QGM2
from core.concurrency import AsyncGate


class ConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_gate(self):
        g = AsyncGate(1); seen = []
        async def task(x):
            async with g:
                seen.append(x); await asyncio.sleep(0.01)
        await asyncio.gather(task(1), task(2))
        self.assertEqual(sorted(seen), [1, 2]); self.assertEqual(g.peak, 1); self.assertEqual(g.active, 0)


if __name__ == "__main__":
    unittest.main()
