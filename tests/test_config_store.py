import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from qgm.features.config import store


class _Log:
    def warning(self, *a):
        pass


class ConfigStoreTest(unittest.TestCase):
    def test_read_path_and_legacy(self):
        cfg = {"templates": {"a": "x"}, "old": "y"}
        self.assertEqual(store.read_path(cfg, ("templates", "a")), "x")
        self.assertEqual(store.read_config_value(cfg, ("templates", "b"), default="d", legacy_keys=("old",)), "y")
        self.assertEqual(store.read_config_value(cfg, ("templates", "z"), default="d"), "d")

    def test_tpl_formats_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            host = SimpleNamespace(_plugin_data_dir=lambda: d, logger=_Log())
            store.save_tpl_formats(host, {"a": {"type": "text"}})
            self.assertEqual(store.load_tpl_formats(host), {"a": {"type": "text"}})
            self.assertEqual(store.tpl_format({"a": {"type": "text"}}, "a", ("text", "markdown")), "text")


if __name__ == "__main__":
    unittest.main()
