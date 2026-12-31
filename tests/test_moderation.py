"""单元测试：内容审核核心。"""
import sys
import tempfile
import unittest
from pathlib import Path
from _util import QGM2, ROOT
from core.storage import SQLiteStore
from core.moderation import ModerationEngine, normalize_text
from core.pipeline import ModerationPipeline


class ModerationTests(unittest.IsolatedAsyncioTestCase):
    def test_normalize(self):
        self.assertEqual(normalize_text("  A\u200bD  "), "ad")
        self.assertEqual(normalize_text("ＡＤ"), "ad")

    def test_keyword_and_cache_flags(self):
        e = ModerationEngine()
        r1 = e.evaluate("g1", "低价广告", ["广告"])
        self.assertEqual(r1["result"], "violation"); self.assertFalse(r1["cache_hit"])
        r2 = e.evaluate("g1", "低价广告", ["广告"])
        self.assertTrue(r2["cache_hit"])
        r3 = e.evaluate("g1", "正常讨论", [], enable_model=False)
        self.assertEqual(r3["result"], "normal")
        r4 = e.evaluate("g1", "正常讨论", [], enable_model=True)
        self.assertEqual(r4["result"], "needs_model")

    async def test_pipeline_dry_run_and_model(self):
        with tempfile.TemporaryDirectory() as d:
            store = SQLiteStore(Path(d) / "qgm2.sqlite3"); store.init()
            store.set_group_setting("g1", "audit_enabled", True)
            store.set_group_setting("g1", "keywords", ["广告"])
            store.set_group_setting("g1", "enable_model", False)
            pipe = ModerationPipeline(store, ModerationEngine())
            r = await pipe.handle_text_async("g1", "u1", "低价广告", "QQ名", ["广告"])
            self.assertEqual(r["result"], "violation")
            self.assertEqual(store.recent_verdicts("g1")[0]["action"], "dry_run")
            # model path
            store.set_group_setting("g1", "keywords", [])
            store.set_group_setting("g1", "enable_model", True)
            async def caller(group_id, text, cfg, decision):
                return {"result": "normal", "reason": "ok"}
            pipe2 = ModerationPipeline(store, ModerationEngine(), caller)
            r2 = await pipe2.handle_text_async("g1", "u1", "今天天气不错")
            self.assertEqual(r2["result"], "normal"); self.assertEqual(r2["source"], "model")

    async def test_model_failure_not_normal(self):
        with tempfile.TemporaryDirectory() as d:
            store = SQLiteStore(Path(d) / "qgm2.sqlite3"); store.init()
            store.set_group_setting("g1", "audit_enabled", True)
            store.set_group_setting("g1", "enable_model", True)
            async def boom(*args):
                raise RuntimeError("boom")
            pipe = ModerationPipeline(store, ModerationEngine(), boom)
            r = await pipe.handle_text_async("g1", "u1", "普通消息")
            self.assertEqual(r["result"], "needs_model")
            self.assertIn("model_failed", r["reason"])


if __name__ == "__main__":
    unittest.main()
