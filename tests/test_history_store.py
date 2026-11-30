import tempfile
import unittest
from pathlib import Path

from qgm.features.records import history_store


class HistoryStoreTest(unittest.TestCase):
    def test_roundtrip_and_sweep(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "mute_history.json")
            records = {"g": [
                {"id": 1, "status": "active", "expire_at": 100},
                {"id": 2, "status": "active", "expire_at": 9999999999},
            ]}
            history_store.save_grouped(path, 2, records)
            loaded, seq = history_store.load_grouped(path)
            self.assertEqual(seq, 2)
            self.assertEqual(len(loaded["g"]), 2)
            self.assertEqual(history_store.sweep_expired(loaded, now=1000), 1)
            self.assertEqual(loaded["g"][0]["status"], "expired")
            self.assertEqual(loaded["g"][1]["status"], "active")

    def test_record_factories_and_limit(self):
        from qgm.features.records import history_store
        rec = history_store.make_mute_record(1, "g", "p", "u", "n", "r", 60, 123, "op", "opn", lambda x: f"{x}s")
        self.assertEqual(rec["duration_text"], "60s")
        box = {}
        for i in range(3):
            history_store.append_limited(box, "g", {"id": i}, 2)
        self.assertEqual([r["id"] for r in box["g"]], [1, 2])

    def test_bad_file_returns_empty(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "bad.json")
            Path(path).write_text("{broken", encoding="utf-8")
            self.assertEqual(history_store.load_grouped(path), ({}, 0))


if __name__ == "__main__":
    unittest.main()
