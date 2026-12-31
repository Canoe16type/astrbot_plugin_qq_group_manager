"""单元测试：模型 token 提取、缓存命中落库与撤销后前科不计。"""
import tempfile, unittest, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.app.moderation_mixin import ModerationMixin
from astrbot_plugin_qq_group_manager.qgm2.core.storage import SQLiteStore


class _Obj:
    def __init__(self, **kw): self.__dict__.update(kw)
class _Resp:
    def __init__(self, usage=None, raw=None): self.usage = usage; self.raw_completion = raw


class ModelUsageTests(unittest.TestCase):
    def setUp(self):
        class Dummy(ModerationMixin):
            def __init__(self): self._model_metrics = {}
        self.obj = Dummy()

    def test_token_usage_object(self):
        usage = _Obj(input_other=100, input_cached=20, output=30, input=120, total=150)
        r = self.obj._extract_usage_tokens(_Resp(usage=usage))
        self.assertEqual((r["prompt_tokens"], r["completion_tokens"], r["total_tokens"], r["cached_tokens"]), (120, 30, 150, 20))

    def test_openai_dict_and_raw_completion_object(self):
        r = self.obj._extract_usage_tokens(_Resp(usage={"prompt_tokens": 88, "completion_tokens": 12, "total_tokens": 100,
                                                        "prompt_tokens_details": {"cached_tokens": 8}}))
        self.assertEqual((r["prompt_tokens"], r["completion_tokens"], r["total_tokens"], r["cached_tokens"]), (88, 12, 100, 8))
        raw = _Obj(usage=_Obj(prompt_tokens=50, completion_tokens=5, total_tokens=55))
        r2 = self.obj._extract_usage_tokens(_Resp(usage=None, raw=raw))
        self.assertEqual((r2["prompt_tokens"], r2["completion_tokens"], r2["total_tokens"]), (50, 5, 55))

    def test_cached_tokens_for_usage_dict_input_other(self):
        r = self.obj._extract_usage_tokens(_Resp(usage={"input_other": 40, "input_cached": 10, "output": 3}))
        self.assertEqual((r["prompt_tokens"], r["completion_tokens"], r["total_tokens"], r["cached_tokens"]), (50, 3, 53, 10))


class PriorCountTests(unittest.TestCase):
    def test_revoked_and_dry_run_excluded(self):
        with tempfile.TemporaryDirectory() as td:
            st = SQLiteStore(Path(td) / "q.db"); st.init()
            v1 = st.record_verdict("g1", "violation", user_id="u1", source="model", reason="x", action="mute")
            st.add_penalty("g1", "u1", "mute", reason="x", verdict_id=v1)
            self.assertEqual(st.count_user_violations("g1", "u1"), 1)
            # 当前判定自身排除
            self.assertEqual(st.count_user_violations("g1", "u1", exclude_verdict_id=v1), 0)
            # dry_run 试跑不计前科
            st.record_verdict("g1", "violation", user_id="u1", source="model", reason="x", action="dry_run", dry_run=1)
            self.assertEqual(st.count_user_violations("g1", "u1"), 1)
            # 撤销处罚后对应判定不再计前科
            pid = st.list_penalties("g1")[0]["id"]
            st.mark_penalty_revoked(pid, "admin", "mistake")
            self.assertEqual(st.count_user_violations("g1", "u1"), 0)

    def test_cache_hit_column_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            st = SQLiteStore(Path(td) / "q.db"); st.init()
            vid = st.record_verdict("g1", "normal", user_id="u1", source="model", reason="ok", cache_hit=1)
            self.assertEqual(int(st.get_verdict(vid).get("cache_hit") or 0), 1)


if __name__ == "__main__":
    unittest.main()
