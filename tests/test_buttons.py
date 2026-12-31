"""单元测试：buttons 相关测试。"""
import unittest
from _util import QGM2
from core.buttons import encode_join_action, parse_join_action, build_join_keyboard, OP_APPROVE, OP_DECLINE


class ButtonTests(unittest.TestCase):
    def test_encode_parse(self):
        data = encode_join_action(OP_APPROVE, "u1", "2026-12-24T10:00:00Z")
        p = parse_join_action(data)
        self.assertEqual(p["op"], "a"); self.assertEqual(p["member_openid"], "u1")
        self.assertIsNone(parse_join_action("bad"))
        self.assertIsNone(parse_join_action("qgm2:ja:1:xxx"))

    def test_keyboard(self):
        kb = build_join_keyboard([{"member_openid": "u1", "apply_at": "t1"}], permission="admin", max_requests=3)
        rows = kb["content"]["rows"]
        self.assertEqual(len(rows), 1); self.assertEqual(len(rows[0]["buttons"]), 2)
        self.assertEqual(rows[0]["buttons"][0]["action"]["permission"]["type"], 1)
        self.assertEqual(rows[0]["buttons"][0]["render_data"]["label"], "通过")
        self.assertIn("group_id", rows[0]["buttons"][0])
        kb2 = build_join_keyboard([{"member_openid": "u1"}], permission="everyone")
        self.assertEqual(kb2["content"]["rows"][0]["buttons"][0]["action"]["permission"]["type"], 2)


if __name__ == "__main__":
    unittest.main()


class JoinButtonIdTests(unittest.TestCase):
    def test_join_button_id_roundtrip_and_status_reset(self):
        from astrbot_plugin_qq_group_manager.qgm2.core.buttons import encode_join_button_id, parse_join_button_id
        bid = encode_join_button_id("a", "0123456789ABCDEF0123456789ABCDEF")
        self.assertLessEqual(len(bid), 64)
        self.assertTrue(bid.startswith("qgm2a"))
        self.assertTrue(bid.isalnum(), bid)
        self.assertEqual(parse_join_button_id(bid)["member_openid"], "0123456789ABCDEF0123456789ABCDEF")

    def test_reapply_resets_pending_status(self):
        import tempfile
        from pathlib import Path
        from astrbot_plugin_qq_group_manager.qgm2.core.storage import SQLiteStore
        with tempfile.TemporaryDirectory() as td:
            s = SQLiteStore(Path(td) / "j.db"); s.init()
            gid = "default::g1"; uid = "u1"
            s.save_join_requests(gid, [{"member_openid": uid, "username": "A", "join_request_id": "j1"}])
            s.set_join_request_status(gid, uid, "approved")
            self.assertEqual(len(s.list_join_requests(gid, "pending")), 0)
            s.save_join_requests(gid, [{"member_openid": uid, "username": "A", "join_request_id": "j2"}])
            self.assertEqual(len(s.list_join_requests(gid, "pending")), 1)
            self.assertEqual(s.get_join_request_raw(gid, uid).get("join_request_id"), "j2")
