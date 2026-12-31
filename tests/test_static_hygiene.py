"""单元测试：static hygiene 相关测试。"""
import ast
import sys
import unittest
from pathlib import Path
from _util import ROOT

PLUGIN_ROOT = ROOT
CORE = PLUGIN_ROOT / "qgm2" / "core"
ALLOWED_LOCAL = {"astrbot", "httpx"}


class StaticHygieneTests(unittest.TestCase):
    def test_core_has_no_astrbot_or_third_party_imports(self):
        stdlib = set(sys.stdlib_module_names) | {"core", "__future__"}
        for p in CORE.rglob("*.py"):
            tree = ast.parse(p.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(top, stdlib, f"{p}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    self.assertIn(top, stdlib, f"{p}: from {node.module}")

    def test_no_forbidden_runtime_patterns(self):
        for p in PLUGIN_ROOT.rglob("*.py"):
            if "__pycache__" in p.parts or "tests" in p.parts:
                continue
            text = p.read_text(encoding="utf-8")
            self.assertNotIn("import logging", text, str(p))
            self.assertNotIn("setattr(", text, str(p))
            for bad in ("platform._client", "platform._api", "self._client", "self._api", "._client", "._api"):
                self.assertNotIn(bad, text, f"{p}: {bad}")
            self.assertNotIn("import requests", text, str(p))
            self.assertNotIn("import aiohttp", text, str(p))

    def test_metadata_version_and_compat(self):
        meta = (PLUGIN_ROOT / "metadata.yaml").read_text(encoding="utf-8")
        self.assertIn("name: astrbot_plugin_qq_group_manager", meta)
        self.assertIn('astrbot_version: ">=4.26.0,<5"', meta)
        self.assertIn("views:", meta)
        self.assertIn("name: qgm2", meta)


if __name__ == "__main__":
    unittest.main()
