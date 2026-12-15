import os
import tempfile
import time
import unittest
from pathlib import Path

from qgm.features.audit import evidence


class _Host:
    def __init__(self, root, cfg):
        self.root = root
        self.cfg = cfg
        self.logger = self

    def _plugin_data_dir(self):
        return self.root

    def _read_config_value(self, path, default=None, legacy_keys=()):
        return self.cfg.get(path[-1], default)

    def warning(self, *a, **k):
        pass


class EvidenceTest(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_save_does_not_download(self):
        with tempfile.TemporaryDirectory() as d:
            h = _Host(d, {"save_images": False})
            self.assertEqual(await evidence.save_images(h, "g", ["https://img/x.png"]), [])

    def test_cleanup_removes_expired_files(self):
        with tempfile.TemporaryDirectory() as d:
            h = _Host(d, {"save_images": True, "image_keep_days": 1, "image_quota_mb": 200})
            root = Path(d) / "image_evidence" / "2020-01-01"
            root.mkdir(parents=True)
            f = root / "old.jpg"
            f.write_bytes(b"x" * 100)
            old = time.time() - 3 * 86400
            os.utime(f, (old, old))
            res = evidence.cleanup(h)
            self.assertFalse(f.exists())
            self.assertGreaterEqual(res["removed"], 1)


if __name__ == "__main__":
    unittest.main()
