"""统一记录查询层。"""

import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent))

import importlib  # noqa: E402
query = importlib.import_module("plugins.astrbot_plugin_qq_group_manager.qgm.features.records.query")  # noqa: E402


def _host():
    return SimpleNamespace(
        mod=SimpleNamespace(list_verdicts=lambda group="", limit=100: [
            {"id": 1, "group": "g", "target": "u1", "target_name": "小明",
             "created_at": 100, "executed": True, "action": "mute",
             "reason": "广告", "category_public": "广告引流"},
            {"id": 2, "group": "g", "target": "u2", "target_name": "小红",
             "created_at": 300, "executed": False, "dry_run": True,
             "action": "none", "reason": "测试"},
        ]),
        _mute_history={"g": [
            {"id": 1, "group_openid": "g", "member_openid": "u1", "username": "小明",
             "mute_at": 200, "status": "active", "reason": "刷屏", "seconds": 600},
        ]},
        _recall_history={"g": [
            {"id": 1, "group_openid": "g", "recalled_at": 150, "operator": "op",
             "message_id": "m1", "event_id": "e1", "source": "quote"},
        ]},
    )


class RecordsQueryTest(unittest.TestCase):
    def setUp(self):
        self.host = _host()
        self.kick = [{"id": 7, "ts": 250, "group": "g", "ok": True,
                      "operator": "op", "reason": "刷屏",
                      "targets": [{"openid": "u1", "name": "小明"},
                                  {"openid": "u3", "name": "小刚"}]}]
        self.patcher = patch.object(query.kick_record, "iter_rows", return_value=self.kick)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def test_order_and_prefix(self):
        rows = query.query(self.host, group="g", limit=10)
        self.assertEqual([r.display_id for r in rows], ["V2", "K7", "M1", "R1", "V1"])
        self.assertFalse(rows[0].ok)

    def test_target_matches_kick_multi(self):
        rows = query.query(self.host, group="g", target_id="u3")
        self.assertEqual([r.display_id for r in rows], ["K7"])
        rows = query.query(self.host, group="g", target_id="u1")
        self.assertEqual({r.display_id for r in rows}, {"K7", "M1", "V1"})

    def test_kind_and_since(self):
        self.assertEqual([r.kind for r in query.query(self.host, group="g", kinds=["mute"])], ["mute"])
        rows = query.query(self.host, group="g", since=180)
        self.assertEqual([r.display_id for r in rows], ["V2", "K7", "M1"])

    def test_legacy_recall(self):
        row = query.get(self.host, "R1", group="g")
        self.assertTrue(row.legacy)
        self.assertNotIn("R1", [r.display_id for r in query.query(self.host, group="g", target_id="u1")])

    def test_page_and_target_text(self):
        rows, total = query.query_page(self.host, group="g", target_text="小", page=1, per_page=2)
        self.assertEqual(total, 4)
        self.assertEqual(len(rows), 2)
        rows, total = query.query_page(self.host, group="g", target_text="u3", page=1, per_page=2)
        self.assertEqual([r.display_id for r in rows], ["K7"])
        self.assertEqual(total, 1)

    def test_usage_summary_and_detail(self):
        self.host.mod.list_verdicts = lambda group="", limit=100: [{
            "id": 9, "group": "g", "target": "u1", "target_name": "小明",
            "created_at": 900, "executed": True, "action": "mute", "reason": "广告",
            "usage": {"input": 100, "cached": 50, "output": 20, "total": 170},
            "latency_ms": 300, "model": "test-model",
        }]
        query.invalidate(self.host)
        row = query.get(self.host, "V9", group="g")
        self.assertEqual(row.detail["usage"]["total"], 170)
        self.assertEqual(row.detail["model"], "test-model")
        u = query.usage_summary(self.host, group="g")
        self.assertEqual(u["calls"], 1)
        self.assertEqual(u["cache_rate"], 0.333)
        self.assertEqual(u["avg_latency_ms"], 300)

    def test_verdict_day_stats(self):
        self.host.mod.list_verdicts = lambda group="", limit=100: [{
            "id": 10, "group": "g", "target": "u1", "created_at": time.time(),
            "executed": True, "violation": True, "action": "mute",
            "usage": {"input": 10, "cached": 20, "output": 5, "total": 35},
            "latency_ms": 100,
        }]
        query.invalidate(self.host)
        d = query.verdict_day_stats(self.host, "g")
        self.assertEqual((d["judged"], d["confirmed"], d["executed"], d["calls"]), (1, 1, 1, 1))
        self.assertEqual(d["cache_rate"], 0.667)

    def test_cache_invalidates_when_status_changes(self):
        row = query.get(self.host, "M1", group="g")
        self.assertEqual(row.result, "禁言中")
        self.host._mute_history["g"][0]["status"] = "unmuted"
        row = query.get(self.host, "M1", group="g")
        self.assertEqual(row.result, "已解禁")

    def test_get_invalid(self):
        self.assertIsNone(query.get(self.host, "X1", group="g"))
        self.assertIsNone(query.get(self.host, "V999", group="g"))


if __name__ == "__main__":
    unittest.main()
