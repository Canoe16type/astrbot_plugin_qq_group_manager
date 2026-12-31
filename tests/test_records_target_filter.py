"""单元测试：群主视为管理员；记录 判定 @成员 按目标用户过滤。"""
import asyncio, tempfile, unittest, sys
from pathlib import Path
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.main import QQGroupManagerPlugin
from astrbot_plugin_qq_group_manager.qgm2.core.storage import SQLiteStore


class _Ev:
    def __init__(self, text, sender):
        self.message_str = text; self.platform_id = "botA"; self.sender = sender; self.message_obj = SimpleNamespace(sender=SimpleNamespace(user_id=sender))
    def get_sender_id(self): return self.sender
    def get_sender_name(self): return "管理员"
    def get_platform_id(self): return "botA"
    def get_group_id(self): return "G1"
    def plain_result(self, text): return SimpleNamespace(text=text)


class RecordsTargetTests(unittest.TestCase):
    def test_owner_is_admin_and_records_filter_by_target_mention(self):
        with tempfile.TemporaryDirectory() as td:
            o = object.__new__(QQGroupManagerPlugin)
            o.store = SQLiteStore(Path(td) / "q.db"); o.store.init()
            gid = "botA::G1"
            o.store.ensure_group(gid, alias="测试群", platform_id="botA")
            o.store.set_group_owner(gid, "OWNER1")
            o.store.upsert_member_seen(gid, "U1", username="独木舟", group_nickname="")
            o.store.record_verdict(gid, "violation", user_id="U1", source="model", reason="刷屏测试", content_text="测试内容")
            o.store.record_verdict(gid, "normal", user_id="U2", source="model", reason="正常", content_text="正常内容")
            o._settings = lambda: {}
            o.context = SimpleNamespace()
            o._event_gid = lambda ev: gid
            o._extract_mentions = lambda ev: [{"id": "U1"}]
            o._ctx_log = lambda *a, **k: None
            sent = []
            async def fake_report(ev, key, vars, fb, **kw):
                sent.append((key, vars, fb)); return None
            o._report_send = fake_report
            ev = _Ev("/群管 记录 判定 @独木舟", "OWNER1")
            self.assertTrue(o._is_admin(ev))
            async def run():
                return [x async for x in o._impl_cmd_records(ev, "判定", "@独木舟")]
            asyncio.run(run())
            self.assertTrue(sent)
            key, vars, fb = sent[-1]
            self.assertEqual(key, "msg_records_table")
            self.assertIn("独木舟", vars["表格"])
            self.assertIn("刷屏测试", vars["表格"])
            self.assertNotIn("normal", vars["表格"])


if __name__ == "__main__":
    unittest.main()
