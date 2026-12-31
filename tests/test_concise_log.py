"""单元测试：简洁日志模式过滤与日志级别枚举文案。"""
import unittest, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.app.qq_events_mixin import QQEventsMixin


class _Buf:
    def __init__(self): self.rows = []
    def add(self, *a, **k): self.rows.append((a, k))


class _Fake(QQEventsMixin):
    def __init__(self, concise=True, level="DEBUG"):
        self.cfg = {"log_concise": concise, "log_level": level, "log_to_file": False}
        self.log_buffer = _Buf(); self.day_log = None
    def _settings(self): return self.cfg


class ConciseLogTests(unittest.TestCase):
    def test_concise_drops_debug_and_routine_info_keeps_decision_and_error(self):
        f = _Fake(True)
        QQEventsMixin._log(f, "DEBUG", "media", "stt", op="stt", result="ok")
        QQEventsMixin._log(f, "INFO", "template", "send", op="send", result="ok")
        QQEventsMixin._log(f, "INFO", "cleanup", "run", op="cleanup_run", result="ok")
        QQEventsMixin._log(f, "INFO", "moderation", "命中规则违规", op="violation", result="violation")
        QQEventsMixin._log(f, "INFO", "action", "已禁言", op="mute", result="ok")
        QQEventsMixin._log(f, "WARN", "template", "发送失败", op="send", result="failed")
        msgs = [r[0][2] for r in f.log_buffer.rows]
        self.assertEqual(len(msgs), 3, msgs)
        self.assertTrue(any("违规" in m for m in msgs))
        self.assertTrue(any("禁言" in m for m in msgs))
        self.assertTrue(any("发送失败" in m for m in msgs))

    def test_non_concise_keeps_info(self):
        f = _Fake(False)
        QQEventsMixin._log(f, "INFO", "template", "send", op="send", result="ok")
        self.assertEqual(len(f.log_buffer.rows), 1)


if __name__ == "__main__":
    unittest.main()
