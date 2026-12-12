import tempfile
import unittest
from pathlib import Path

from qgm.kernel import data_health


class DataHealthTest(unittest.TestCase):
    def test_inspect_and_backup(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "known_groups.json").write_text('{"g":"bot"}', encoding="utf-8")
            (root / "mod_verdicts.jsonl").write_text("{}\n", encoding="utf-8")
            info = data_health.inspect(root)
            self.assertEqual(info["missing"], [x for x in data_health.FILES if x not in ("known_groups.json", "mod_verdicts.jsonl")])
            self.assertEqual(info["errors"], [])
            dest = Path(data_health.backup(root, keep=3))
            self.assertTrue((dest / "known_groups.json").exists())
            self.assertTrue((dest / "mod_verdicts.jsonl").exists())
            for _ in range(4):
                data_health.backup(root, keep=3)
            self.assertEqual(len(data_health.list_backups(root)), 3)
            name = data_health.list_backups(root)[-1]
            (root / "known_groups.json").write_text("{}", encoding="utf-8")
            restored = data_health.restore_backup(root, name)
            self.assertIn("known_groups.json", restored)
            fn, raw = data_health.export_zip(root, name)
            self.assertTrue(fn.endswith(".zip"))
            self.assertTrue(fn.startswith("astrbot_plugin_qq_group_manager-"))
            other = Path(d) / "other"
            other.mkdir()
            imported = data_health.import_zip(other, "qgm-backup-import-1", raw)
            self.assertIn("known_groups.json", imported)
            self.assertFalse((other / "known_groups.json").exists())
            imported_info = next(x for x in data_health.backup_info(other) if x["name"] == "qgm-backup-import-1")
            self.assertEqual(imported_info["kind"], "import")
            restored_import = data_health.restore_backup(other, "qgm-backup-import-1")
            self.assertIn("known_groups.json", restored_import)
            self.assertTrue((other / "known_groups.json").exists())
            data_health.delete_backup(other, "qgm-backup-import-1")
            self.assertNotIn("qgm-backup-import-1", data_health.list_backups(other))

    def test_repair_missing_creates_safe_defaults_without_business_data(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            repaired = data_health.repair_missing(root)
            self.assertIn("member_group_prefs.json", repaired)
            self.assertEqual((root / "member_group_prefs.json").read_text(encoding="utf-8").strip(), "{}")
            # 不自动造规则/判定
            self.assertFalse((root / "mod_rules.json").exists())
            self.assertFalse((root / "mod_verdicts.jsonl").exists())

    def test_import_zip_rejects_path_traversal(self):
        import io, json, zipfile
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("manifest.json", json.dumps({"app": "astrbot_plugin_qq_group_manager"}))
                z.writestr("../evil.json", "{}")
            with self.assertRaises(ValueError):
                data_health.import_zip(root, "evil-import", buf.getvalue())
            self.assertFalse((root.parent / "evil.json").exists())

    def test_restore_failure_rolls_back(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "known_groups.json").write_text('{"v":"old"}', encoding="utf-8")
            backup_dir = Path(data_health.backup(root, keep=3))
            name = backup_dir.name
            backup_root = backup_dir
            (root / "known_groups.json").write_text('{"v":"new"}', encoding="utf-8")
            real_copy = data_health.shutil.copy2
            def fail_restore(a, b, *args, **kwargs):
                if str(a).startswith(str(backup_root)):
                    raise OSError("simulated restore failure")
                return real_copy(a, b, *args, **kwargs)
            data_health.shutil.copy2 = fail_restore
            try:
                with self.assertRaises(OSError):
                    data_health.restore_backup(root, name)
            finally:
                data_health.shutil.copy2 = real_copy
            self.assertEqual((root / "known_groups.json").read_text(encoding="utf-8"), '{"v":"new"}')

    def test_inspect_detects_jsonl_and_custom_lexicon_errors(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "mod_verdicts.jsonl").write_text('{"id":1}\nnot-json\n', encoding="utf-8")
            (root / "lexicons").mkdir()
            (root / "lexicons" / "bad.json").write_text("{oops", encoding="utf-8")
            info = data_health.inspect(root)
            self.assertIn("mod_verdicts.jsonl", info["errors"])
            self.assertIn("lexicons/bad.json", info["errors"])
            verdict = next(f for f in info["files"] if f["name"] == "mod_verdicts.jsonl")
            self.assertIn("1 行解析失败", verdict["error"])

    def test_restore_old_backup_without_lexicons(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "known_groups.json").write_text('{"v":"old"}', encoding="utf-8")
            name = Path(data_health.backup(root, keep=3)).name
            (root / "known_groups.json").write_text('{"v":"new"}', encoding="utf-8")
            data_health.restore_backup(root, name)
            self.assertEqual((root / "known_groups.json").read_text(encoding="utf-8"), '{"v":"old"}')

    def test_backup_logs_reason_and_name(self):
        class L:
            def __init__(self): self.lines=[]
            def info(self, msg): self.lines.append(msg)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/"known_groups.json").write_text("{}",encoding="utf-8")
            log=L(); dest=data_health.backup(root, kind="auto", reason="clear-records", logger=log)
            self.assertTrue(any("kind=auto" in x and "reason=clear-records" in x and Path(dest).name in x for x in log.lines))

    def test_backup_list_data_cap(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "known_groups.json").write_text("{}", encoding="utf-8")
            data_health.backup(root, keep=3)
            rows = data_health.backup_info(root, include_data=True, max_total_data=1)
            self.assertTrue(rows)
            self.assertNotIn("data", rows[0])

    def test_bad_json_reports_error(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "known_groups.json").write_text("{broken", encoding="utf-8")
            info = data_health.inspect(root)
            self.assertIn("known_groups.json", info["errors"])


if __name__ == "__main__":
    unittest.main()
