import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class BackupContractTest(unittest.TestCase):
    def test_backup_route_registered(self):
        text = (ROOT / "qgm/web/registry.py").read_text(encoding="utf-8")
        self.assertIn("/mod/backups", text)
        self.assertIn("web_mod_backups", text)

    def test_backup_handler_has_actions(self):
        text = (ROOT / "qgm/features/status/web.py").read_text(encoding="utf-8")
        for action in ("create", "restore", "export", "import", "delete"):
            self.assertIn(f'action == "{action}"', text)


if __name__ == "__main__":
    unittest.main()
