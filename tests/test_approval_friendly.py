"""单元测试：入群审批友好提示与流程。"""
import json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from _util import ROOT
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


class FakeReq:
    def __init__(self, query=None, payload=None):
        self.query = query or {}; self.payload = payload or {}; self.method = "POST"
    async def json(self, default=None): return self.payload


class FakeClient:
    def __init__(self):
        self.calls = []
    async def create_join_approval_strategy(self, body):
        self.calls.append(("create", dict(body))); return {"strategy_id": "S_NEW"}
    async def update_join_approval_strategy(self, sid, body):
        self.calls.append(("update", sid, dict(body))); return {"strategy_id": sid}
    async def delete_join_approval_strategy(self, sid):
        self.calls.append(("delete", sid)); return {}
    async def execute_join_approval_strategy(self, sid):
        self.calls.append(("execute", sid)); return {}
    async def update_join_approval_whitelist(self, sid, body):
        self.calls.append(("whitelist", sid, dict(body))); return {}
    async def list_join_approval_strategies(self):
        return {"strategies": [{"strategy_id": "S1", "group_openids": ["G_OPEN_1", "G_OPEN_2"],
                                "is_enable": "on", "remark": "老群友", "whitelist_user_count": 3,
                                "expire_at": "2027-01-01T00:00:00Z"}]}


class FriendlyApprovalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.context = None; self.obj.data_dir = self.root; self.obj.config = {}
        self.obj._panel_last = {}
        from astrbot_plugin_qq_group_manager.qgm2.core.storage import SQLiteStore
        self.obj.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.obj.store.init()
        self.obj.client = FakeClient()
        self.orig = main_mod.get_qq_client
        main_mod.get_qq_client = lambda ctx, pid: self.obj.client if pid else None
        try:
            _rt_mod.get_qq_client = main_mod.get_qq_client
            try: _rt_msg_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_ing_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_mod_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_tpl_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_ts_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_ab_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_ev_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
        except Exception:
            pass
        _tasks_mod.get_qq_client = main_mod.get_qq_client
        _wh_mod.get_qq_client = main_mod.get_qq_client

    async def asyncTearDown(self):
        main_mod.get_qq_client = self.orig
        try:
            _rt_mod.get_qq_client = main_mod.get_qq_client
            try: _rt_msg_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_ing_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_mod_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_tpl_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_ts_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_ab_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
            try: _rt_ev_mod.get_qq_client = _rt_mod.get_qq_client
            except Exception: pass
        except Exception:
            pass
        _tasks_mod.get_qq_client = main_mod.get_qq_client
        _wh_mod.get_qq_client = main_mod.get_qq_client
        self.tmp.cleanup()

    def set_req(self, payload=None, query=None):
        main_mod.request = FakeReq(query, payload)
        try:
            _rt_mod.request = main_mod.request
            try: _rt_msg_mod.request = _rt_mod.request
            except Exception: pass
            try: _rt_ing_mod.request = _rt_mod.request
            except Exception: pass
            try: _rt_mod_mod.request = _rt_mod.request
            except Exception: pass
            try: _rt_tpl_mod.request = _rt_mod.request
            except Exception: pass
            try: _rt_ts_mod.request = _rt_mod.request
            except Exception: pass
            try: _rt_ab_mod.request = _rt_mod.request
            except Exception: pass
            try: _rt_ev_mod.request = _rt_mod.request
            except Exception: pass
        except Exception:
            pass

    async def test_create_strategy_by_numeric_group_ids(self):
        self.set_req({"platform_id": "p1", "groups": "123456, 654321", "remark": "老群友回流",
                      "is_enable": True, "expire_at": "2027-01-01T12:00"})
        r = json.loads((await self.obj.web_approval_save()).body.decode())
        self.assertTrue(r["ok"], r)
        kind, body = self.obj.client.calls[0]
        self.assertEqual(kind, "create")
        self.assertEqual(body["group_ids"], [123456, 654321])
        self.assertNotIn("group_openids", body)
        self.assertEqual(body["is_enable"], "on")
        self.assertTrue(body["expire_at"].endswith("Z"))
        self.assertEqual(body["remark"], "老群友回流")

    async def test_create_strategy_by_openids_and_mixed_validation(self):
        self.set_req({"platform_id": "p1", "groups": "ABC_OPENID, DEF_OPENID", "is_enable": False})
        r = json.loads((await self.obj.web_approval_save()).body.decode())
        self.assertTrue(r["ok"], r)
        body = self.obj.client.calls[-1][1]
        self.assertEqual(body["group_openids"], ["ABC_OPENID", "DEF_OPENID"])
        self.assertEqual(body["is_enable"], "off")
        # mixed numeric / non-numeric must fail with friendly Chinese message
        self.set_req({"platform_id": "p1", "groups": "123456, ABC_OPENID"})
        r = json.loads((await self.obj.web_approval_save()).body.decode())
        self.assertFalse(r["ok"])
        self.assertIn("不能混填", r["error"]["message"])
        # empty groups on create
        self.set_req({"platform_id": "p1", "groups": ""})
        r = json.loads((await self.obj.web_approval_save()).body.decode())
        self.assertFalse(r["ok"])
        self.assertIn("至少", r["error"]["message"])

    async def test_update_strategy_with_group_action(self):
        self.set_req({"platform_id": "p1", "strategy_id": "S1", "groups": "NEW_OPENID",
                      "group_op": "add", "remark": "改名", "is_enable": True})
        r = json.loads((await self.obj.web_approval_save()).body.decode())
        self.assertTrue(r["ok"], r)
        kind, sid, body = self.obj.client.calls[-1]
        self.assertEqual(kind, "update"); self.assertEqual(sid, "S1")
        self.assertEqual(body["remark"], "改名")
        self.assertEqual(body["group_action"], {"op": "add", "group_openids": ["NEW_OPENID"]})

    async def test_whitelist_friendly(self):
        self.set_req({"platform_id": "p1", "strategy_id": "S1", "op": "add", "users": "123456, 987654\n111222"})
        r = json.loads((await self.obj.web_approval_whitelist()).body.decode())
        self.assertTrue(r["ok"], r)
        kind, sid, body = self.obj.client.calls[-1]
        self.assertEqual(kind, "whitelist"); self.assertEqual(sid, "S1")
        self.assertEqual(body, {"op": "add", "whitelist_users": ["123456", "987654", "111222"]})
        self.assertEqual(r["count"], 3)
        self.set_req({"platform_id": "p1", "strategy_id": "S1", "op": "del", "users": "abc"})
        r = json.loads((await self.obj.web_approval_whitelist()).body.decode())
        self.assertFalse(r["ok"]); self.assertIn("纯数字 QQ 号", r["error"]["message"])

    async def test_strategy_list_is_normalized_for_friendly_ui(self):
        self.set_req(query={"platform_id": "p1"})
        r = json.loads((await self.obj.web_auto_approval_list()).body.decode())
        self.assertTrue(r["ok"], r)
        row = r["strategies"][0]
        self.assertTrue(row["enabled"]); self.assertTrue(row["is_enable"])
        self.assertEqual(row["remark"], "老群友")
        self.assertEqual(row["group_count"], 2)
        self.assertEqual(row["whitelist_user_count"], 3)
        self.assertEqual(row["group_mode"], "openid")
        self.assertIsNotNone(row["expire_in_days"])


if __name__ == "__main__":
    unittest.main()
