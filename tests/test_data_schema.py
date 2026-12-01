import tempfile
import unittest
from pathlib import Path

from qgm.kernel import data_schema


class DataSchemaTest(unittest.TestCase):
    def test_read_plugin_version(self):
        self.assertTrue(data_schema.read_plugin_version())

    def test_ensure_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            data = data_schema.ensure(d, "1.14.0")
            self.assertEqual(data["schema"], data_schema.SCHEMA_VERSION)
            self.assertEqual(data["plugin_version"], "1.14.0")
            again = data_schema.ensure(d)
            self.assertEqual(again["schema"], data_schema.SCHEMA_VERSION)
            (Path(d) / "known_groups.json").write_text('{}', encoding="utf-8")
            data_schema.ensure(d)
            from qgm.kernel import data_health
            backups = data_health.backup_info(d)
            self.assertTrue(any(b["kind"] == "auto" for b in backups))


if __name__ == "__main__":
    unittest.main()
