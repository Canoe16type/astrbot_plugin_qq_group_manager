import tempfile
import unittest
from pathlib import Path

from qgm.kernel import data_migration


class DataMigrationTest(unittest.TestCase):
    def test_bad_json_reports_error(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "known_groups.json").write_text("{broken", encoding="utf-8")
            r = data_migration.report(root)
            self.assertEqual(r["status"], "error")
            self.assertTrue(any("known_groups.json" in x for x in r["issues"]))

    def test_normal_json(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "known_groups.json").write_text("{}", encoding="utf-8")
            r = data_migration.report(root)
            self.assertIn(r["status"], ("warn", "ok"))


if __name__ == "__main__":
    unittest.main()
