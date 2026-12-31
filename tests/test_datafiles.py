"""单元测试：datafiles 相关测试。"""
import tempfile, unittest
from pathlib import Path
from _util import ROOT, QGM2
import sys
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.core.datafiles import list_data_files, delete_one, clear_all, is_db_path


class DataFilesTests(unittest.TestCase):
    def test_list_delete_clear_and_path_safety(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root/"logs").mkdir(); (root/"backups").mkdir()
            (root/"qgm2.sqlite3").write_bytes(b"db")
            (root/"logs"/"a.log").write_text("hello", encoding="utf-8")
            (root/"backups"/"b.sqlite3").write_bytes(b"12345")
            info = list_data_files(root)
            self.assertEqual(info["count"], 3)
            self.assertEqual(info["total_size"], 2 + 5 + 5)
            self.assertIn("database", info["categories"])
            db = [f for f in info["files"] if f["path"] == "qgm2.sqlite3"][0]
            self.assertEqual(db["db_role"], "main"); self.assertEqual(db["db_label"], "主数据库")
            self.assertTrue(db["description"] and db["warning"])
            self.assertTrue(is_db_path("qgm2.sqlite3"))
            path, size = delete_one(root, "logs/a.log")
            self.assertEqual(path, "logs/a.log"); self.assertEqual(size, 5)
            with self.assertRaises(ValueError):
                delete_one(root, "../outside")
            with self.assertRaises(FileNotFoundError):
                delete_one(root, "logs/a.log")
            n, freed = clear_all(root)
            self.assertEqual(n, 2); self.assertEqual(freed, 7)
            self.assertEqual(list_data_files(root)["count"], 0)


if __name__ == "__main__":
    unittest.main()
