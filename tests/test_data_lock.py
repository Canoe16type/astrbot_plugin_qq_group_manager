"""全局数据锁的并发行为。"""

from __future__ import annotations

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent))

from plugins.astrbot_plugin_qq_group_manager.qgm.kernel.storage import DATA_LOCK, write_json_atomic


class DataLockTest(unittest.TestCase):
    def test_writer_waits_while_lock_held(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "state.json")
            started = threading.Event()
            done = threading.Event()

            def writer():
                started.set()
                write_json_atomic(path, {"v": 1})
                done.set()

            with DATA_LOCK:
                t = threading.Thread(target=writer)
                t.start()
                self.assertTrue(started.wait(1))
                self.assertFalse(done.wait(0.15), "持锁期间写入不应完成")
            t.join(2)
            self.assertTrue(done.is_set(), "释放锁后写入应完成")
            self.assertTrue(Path(path).exists())


if __name__ == "__main__":
    unittest.main()
