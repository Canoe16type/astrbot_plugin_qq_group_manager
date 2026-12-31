"""单元测试：人工复核绕过模型缓存；自动审核可缓存。"""
import asyncio, unittest, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.core.pipeline import ModerationPipeline


class _Store:
    def all_group_settings(self, gid): return {"record_normal": False}
    def record_verdict(self, *a, **k): return 1


class ReviewCacheTests(unittest.TestCase):
    def _run(self, use_cache):
        calls = []
        async def caller(gid, text, cfg, res, use_cache=True):
            calls.append(use_cache)
            return {"result": "normal", "reason": "ok"}
        p = ModerationPipeline(_Store(), model_caller=caller)
        p.handle_text = lambda *a, **k: {"result": "needs_model", "source": "", "matched": [], "reason": ""}
        asyncio.run(p.handle_text_async("g1", "u1", "text", use_cache=use_cache))
        return calls
    def test_explicit_review_bypasses_cache(self):
        self.assertEqual(self._run(False), [False])
    def test_report_and_auto_share_cache_default(self):
        self.assertEqual(self._run(True), [True])


if __name__ == "__main__":
    unittest.main()
