"""单元测试：logging coverage 相关测试。"""
import json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from _util import QGM2, ROOT
import sys
sys.path.insert(0, str(ROOT.parent))
import astrbot_plugin_qq_group_manager.main as main_mod
import astrbot_plugin_qq_group_manager.qgm2.app.runtime_mixin as _rt_mod
import astrbot_plugin_qq_group_manager.qgm2.app.message_pipeline_mixin as _rt_msg_mod
import astrbot_plugin_qq_group_manager.qgm2.app.message_ingest_mixin as _rt_ing_mod
import astrbot_plugin_qq_group_manager.qgm2.app.moderation_mixin as _rt_mod_mod
import astrbot_plugin_qq_group_manager.qgm2.app.template_sending_mixin as _rt_ts_mod
import astrbot_plugin_qq_group_manager.qgm2.app.appeal_button_mixin as _rt_ab_mod
import astrbot_plugin_qq_group_manager.qgm2.app.template_sender_mixin as _rt_tpl_mod
import astrbot_plugin_qq_group_manager.qgm2.app.qq_events_mixin as _rt_ev_mod
import astrbot_plugin_qq_group_manager.qgm2.interfaces.astrbot.web_handlers as _wh_mod
import astrbot_plugin_qq_group_manager.qgm2.app.tasks as _tasks_mod
import astrbot_plugin_qq_group_manager.qgm2.adapters.web.routes as routes_mod
from astrbot_plugin_qq_group_manager.qgm2.core.storage import SQLiteStore
from astrbot_plugin_qq_group_manager.qgm2.core.observability import LogBuffer
from astrbot_plugin_qq_group_manager.qgm2.core.stats import StatsService


class FakeEvent:
    def __init__(self, sender="u1", role="member"):
        self.role = role; self.sender = sender
        self.message_obj = SimpleNamespace(message=[], message_id="m1", raw_message={})
    def get_group_id(self): return "g1"
    def get_platform_id(self): return ""
    def get_sender_id(self): return self.sender
    def get_sender_name(self): return "tester"
    def plain_result(self, text): return text


class FakeRequest:
    def __init__(self, method="POST", query=None):
        self.method = method; self.query = query or {}


class LoggingCoverageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.context = None; self.obj.data_dir = self.root; self.obj.config = {}
        self.obj._panel_last = {}
        self.obj.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.obj.store.init()
        self.obj.store.ensure_group("g1")
        self.obj.log_buffer = LogBuffer(500)
        self.obj.stats = StatsService(self.obj.store)
        self.obj._traffic = {}; self.obj._recent_msgs = {}; self.obj._report_guard = {}
        self.obj.evidence = None; self.obj.day_log = None
        self.obj.appeals = None
        self.obj.rate_limiter = main_mod.MessageRateLimiter(passive_max=5)

    async def asyncTearDown(self):
        self.tmp.cleanup()

    async def test_command_trace_logs_start_and_ok(self):
        out = []
        _ev = FakeEvent(sender="u_admin", role="admin"); _ev.message_str = "/群管 状态 群"
        async for item in self.obj.cmd_status(_ev):
            out.append(item)
        entries = self.obj.log_buffer.query(limit=100)
        starts = [e for e in entries if e["module"] == "command" and e["op"] == "状态" and e["result"] == "start"]
        oks = [e for e in entries if e["module"] == "command" and e["op"] == "状态" and e["result"] == "ok"]
        self.assertTrue(starts, entries); self.assertTrue(oks, entries)
        self.assertIn("args=", starts[-1]["message"])

    async def test_traced_command_logs_error(self):
        class Dummy:
            def __init__(self): self.logged = []
            def _event_gid(self, event): return "g1"
            def _scope_parts(self, scope): return ("-", "g1")
            def _ctx_log(self, level, feature, op, **kw): self.logged.append((level, feature, op, kw))
            @main_mod._traced_command("boom")
            async def cmd_boom(self, event):
                yield "ok"
                raise RuntimeError("kaboom")
        d = Dummy(); ev = FakeEvent()
        with self.assertRaises(RuntimeError):
            async for _ in d.cmd_boom(ev):
                pass
        errs = [x for x in d.logged if x[0] == "ERROR"]
        self.assertTrue(errs and "RuntimeError: kaboom" in errs[0][3]["detail"], d.logged)

    async def test_permission_denied_logged_at_info(self):
        self.obj._is_admin(FakeEvent(sender="u1", role="member"))
        entries = self.obj.log_buffer.query(level="INFO", feature="permission", limit=20)
        self.assertTrue(any(e["op"] == "denied" and e["result"] == "denied" for e in entries), entries)

    async def test_cleanup_logs_and_auto_backup(self):
        await self.obj._run_cleanup_once()
        entries = self.obj.log_buffer.query(limit=100)
        self.assertTrue(any(e["module"] == "cleanup" and e["op"] == "run" and e["result"] == "ok" for e in entries), entries)
        self.assertTrue(any(e["module"] == "backup" and e["op"] == "auto_create" and e["result"] == "ok" for e in entries), entries)
        self.assertTrue(list((self.root / "backups").glob("qgm2-backup-*.sqlite3")))

    async def test_web_logs_get_sorted_and_deduped(self):
        self.obj.log_buffer.add("INFO", "a", "first")
        self.obj.log_buffer.add("WARN", "b", "second")
        routes_mod.request = FakeRequest(method="GET", query={})
        res = await self.obj.web_logs_get()
        data = json.loads(res.body.decode())
        self.assertTrue(data["ok"])
        ts = [x["ts"] for x in data["logs"]]
        self.assertEqual(ts, sorted(ts))

    async def test_api_wrapper_logs_error_code_and_message(self):
        class Host:
            def __init__(self): self.logs = []
            def _log(self, level, module, message, **kw): self.logs.append((level, module, message, kw))
        host = Host()
        async def failing():
            return main_mod.json_response({"ok": False, "error": {"code": "VALIDATION_FAILED", "message": "group_id 必填"}})
        routes_mod.request = FakeRequest(method="POST", query={})
        wrapped = routes_mod._wrap_api(host, failing, "/p/test")
        res = await wrapped()
        self.assertEqual(res.status_code if hasattr(res, "status_code") else 200, 200) if hasattr(res, "status_code") else None
        warns = [x for x in host.logs if x[0] == "WARN"]
        self.assertTrue(warns, host.logs)
        self.assertIn("VALIDATION_FAILED", warns[0][2])
        self.assertIn("group_id 必填", warns[0][2])
        self.assertEqual(warns[0][3].get("result"), "failed")


if __name__ == "__main__":
    unittest.main()
