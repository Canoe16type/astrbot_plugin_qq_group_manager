import tempfile
import unittest
from pathlib import Path

from qgm.kernel import data_schema


class DataSchemaTest(unittest.TestCase):
    def test_ensure_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            data = data_schema.ensure(d, "1.14.0")
            self.assertEqual(data["schema"], data_schema.SCHEMA_VERSION)
            self.assertEqual(data["plugin_version"], "1.14.0")
            again = data_schema.ensure(d)
            self.assertEqual(again["schema"], data_schema.SCHEMA_VERSION)


if __name__ == "__main__":
    unittest.main()
