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

    def test_bad_file_returns_empty(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "bad.json")
            Path(path).write_text("{broken", encoding="utf-8")
            self.assertEqual(history_store.load_grouped(path), ({}, 0))


if __name__ == "__main__":
    unittest.main()
