"""单元测试：模型缓存。"""
import tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from _util import ROOT
import sys
sys.path.insert(0, str(ROOT.parent))
import astrbot_plugin_qq_group_manager.main as main_mod
import astrbot_plugin_qq_group_manager.qgm2.app.runtime_mixin as _rt_mod
import astrbot_plugin_qq_group_manager.qgm2.app.message_pipeline_mixin as _rt_msg_mod
import astrbot_plugin_qq_group_manager.qgm2.app.message_ingest_mixin as _rt_ing_mod
import astrbot_plugin_qq_group_manager.qgm2.app.moderation_mixin as _rt_mod_mod
import astrbot_plugin_qq_group_manager.qgm2.app.template_sending_mixin as _rt_ts_mod
import astrbot_plugin_qq_group_manager.qgm2.app.appeal_button_mixin as _rt_ab_mod
import astrbot_plugin_qq_group_manager.qgm2.app.template_sender_mixin as _rt_tpl_mod
import astrbot_plugin_qq_group_manager.qgm2.app.qq_events_mixin as _rt_ev_mod
import astrbot_plugin_qq_group_manager.qgm2.interfaces.astrbot.web_handlers as _wh_mod
import astrbot_plugin_qq_group_manager.qgm2.app.tasks as _tasks_mod
from astrbot_plugin_qq_group_manager.qgm2.core.storage import SQLiteStore
from astrbot_plugin_qq_group_manager.qgm2.core.observability import LogBuffer


class FakeCtx:
    def __init__(self): self.calls = 0
    async def llm_generate(self, **kw):
        self.calls += 1
        text = '{"result":"normal","reason":"普通聊天","category_code":"","severity":"","confidence":0.95}'
        usage = SimpleNamespace(input=140, input_other=100, input_cached=40, output=10, total=150)
        return SimpleNamespace(completion_text=text, usage=usage)


class ModelCacheTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.context = FakeCtx(); self.obj.data_dir = self.root; self.obj.config = {}
        self.obj._panel_last = {}; self.obj.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.obj.store.init()
        self.obj.store.ensure_group("g1")
        self.obj.rules = None; self.obj.log_buffer = LogBuffer(100); self.obj._traffic = {}
        self.obj._recent_msgs = {}; self.obj._model_metrics = {"calls": 0, "failures": 0, "retries": 0, "prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0}

    async def asyncTearDown(self):
        self.tmp.cleanup()

    async def test_model_result_cached_and_cached_tokens_recorded(self):
        self.obj.store.set_setting("model_cache_enabled", True)
        cfg = dict(self.obj.store.all_group_settings("g1"), model_id="m1")
        out1 = await self.obj._call_moderation_model("g1", "你好呀", cfg, {})
        self.assertFalse(out1.get("model_cache_hit"))
        self.assertEqual(out1["prompt_tokens"], 140); self.assertEqual(out1["cached_tokens"], 40)
        self.assertEqual(out1["completion_tokens"], 10); self.assertEqual(out1["total_tokens"], 150)
        calls = self.obj.context.calls
        out2 = await self.obj._call_moderation_model("g1", " 你好呀 ", cfg, {})
        self.assertTrue(out2.get("model_cache_hit"))
        self.assertEqual(out2["total_tokens"], 0); self.assertEqual(self.obj.context.calls, calls)
        self.assertEqual(out2["reason"], "普通聊天")
        st = self.obj.store.model_cache_stats()
        self.assertGreaterEqual(st["active"], 1); self.assertGreaterEqual(st["hits"], 1)

    async def test_low_confidence_not_cached(self):
        self.obj.store.set_setting("model_cache_enabled", True)
        cfg = dict(self.obj.store.all_group_settings("g1"), model_id="m1")
        async def low(**kw):
            self.obj.context.calls += 1
            return SimpleNamespace(completion_text='{"result":"normal","reason":"模糊","confidence":0.2}', usage=None)
        self.obj.context.llm_generate = low
        self.obj.context.calls = 0
        a = await self.obj._call_moderation_model("g1", "奇怪的话", cfg, {})
        b = await self.obj._call_moderation_model("g1", "奇怪的话", cfg, {})
        self.assertFalse(a.get("model_cache_hit")); self.assertFalse(b.get("model_cache_hit"))
        self.assertEqual(self.obj.context.calls, 2)
        self.assertEqual(self.obj.store.model_cache_stats()["active"], 0)


if __name__ == "__main__":
    unittest.main()
