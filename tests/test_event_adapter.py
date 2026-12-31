"""单元测试：event adapter 相关测试。"""
import unittest
from _util import QGM2, ROOT
import sys
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.adapters.astrbot.events import from_event


class EventAdapterTests(unittest.TestCase):
    def test_username_and_group_nickname_separate(self):
        class Obj:
            message_id = "m1"
            raw_message = {"author": {"username": "QQ名", "member_nickname": "群名片"}}
        class Event:
            message_str = "hello"
            message_obj = Obj()
            def get_group_id(self): return "g1"
            def get_sender_id(self): return "u1"
            def get_sender_name(self): return "fallback"
        m = from_event(Event())
        self.assertEqual(m.username, "QQ名")
        self.assertEqual(m.group_nickname, "群名片")

    def test_missing_group_nickname_stays_empty(self):
        class Obj:
            message_id = "m1"; raw_message = {}
        class Event:
            message_str = "hi"; message_obj = Obj()
            def get_group_id(self): return "g1"
            def get_sender_id(self): return "u1"
            def get_sender_name(self): return "fallback"
        m = from_event(Event())
        self.assertEqual(m.username, "fallback")
        self.assertEqual(m.group_nickname, "")


if __name__ == "__main__":
    unittest.main()
