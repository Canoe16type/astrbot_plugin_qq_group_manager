"""记录查询缓存与详情索引的性能/合约测试。"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent))

import importlib  # noqa: E402
query = importlib.import_module("plugins.astrbot_plugin_qq_group_manager.qgm.features.records.query")


def _host(n=1000):
    rows = [{
        "id": i, "group": "g", "target": f"u{i}", "target_name": f"成员{i}",
        "created_at": i, "executed": True, "action": "mute", "reason": "测试",
    } for i in range(1, n + 1)]
    return SimpleNamespace(
        mod=SimpleNamespace(list_verdicts=lambda group="", limit=100: rows),
        _mute_history={"g": []}, _recall_history={"g": []},
        _plugin_data_dir=lambda: "/tmp/nonexistent-qgm-perf",
    )


class RecordsPerfTest(unittest.TestCase):
    def test_page_and_detail_hit_cache(self):
        host = _host(1000)
        rows, total = query.query_page(host, group="g", page=1, per_page=50)
        self.assertEqual(total, 1000)
        self.assertEqual(len(rows), 50)
        self.assertEqual(query.get(host, "V500", group="g").target_name, "成员500")

        with patch.object(query, "_build_rows", wraps=query._build_rows) as build:
            query.get(host, "V500", group="g")
            query.query_page(host, group="g", page=2, per_page=50)
            self.assertEqual(build.call_count, 0, "详情/分页不应重建缓存")


if __name__ == "__main__":
    unittest.main()
