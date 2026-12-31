"""单元测试：stats 相关测试。"""
import tempfile, unittest
from pathlib import Path
from _util import QGM2
from core.storage import SQLiteStore
from core.stats import StatsService


class StatsTests(unittest.TestCase):
    def test_overview(self):
        with tempfile.TemporaryDirectory() as d:
            store = SQLiteStore(Path(d) / "q.sqlite3"); store.init()
            svc = StatsService(store)
            self.assertEqual(svc.overview()["groups"], 0)
            store.ensure_group("g1", alias="A"); store.upsert_member_seen("g1", "u1", "n")
            r = svc.group_overview("g1")
            self.assertEqual(r["members"], 1); self.assertEqual(svc.overview()["groups"], 1)
            store.record_verdict("g1", "violation", user_id="u1", source="keyword", matched=[], text_hash="h", reason="", action="dry_run")
            self.assertEqual(svc.window_stats(1, "g1")["violations"], 1)
            self.assertEqual(svc.window_stats(7)["verdicts"], 1)
            daily = svc.daily_stats(7, "g1"); self.assertEqual(len(daily), 7); self.assertEqual(daily[-1]["violations"], 1)
            store.add_penalty("g1", "u1", "mute")
            self.assertEqual(svc.daily_stats(7, "g1")[-1]["penalties"], 1)


if __name__ == "__main__":
    unittest.main()
