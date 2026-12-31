"""单元测试：模板图片/媒体发送。"""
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
from astrbot_plugin_qq_group_manager.qgm2.core.storage import SQLiteStore
from astrbot_plugin_qq_group_manager.qgm2.core.observability import LogBuffer
from astrbot_plugin_qq_group_manager.qgm2.core.rate_limit import MessageRateLimiter


class FakeEvent:
    def __init__(self):
        self.sent = []
        self.message_obj = SimpleNamespace(message_id="m1", message=[])
    def get_group_id(self): return "g1"
    def get_platform_id(self): return ""
    def get_sender_id(self): return "u1"
    def get_sender_name(self): return "测试"
    def plain_result(self, text): return text
    async def send(self, chain): self.sent.append(chain)


class FakeClient:
    def __init__(self): self.uploads = []; self.media = []; self.texts = []
    async def upload_group_file(self, gid, **kw):
        self.uploads.append(kw); return {"file_info": "FILEINFO1"}
    async def send_group_media(self, gid, info, **kw):
        self.media.append((gid, info, kw)); return {"ok": True}
    async def send_group_message(self, gid, text, **kw):
        self.texts.append(text); return {"ok": True}


class TemplateMediaTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.obj = object.__new__(main_mod.QQGroupManagerPlugin)
        self.obj.context = None; self.obj.data_dir = self.root; self.obj.config = {}
        self.obj._panel_last = {}
        self.obj.store = SQLiteStore(self.root / "qgm2.sqlite3"); self.obj.store.init()
        self.obj.store.ensure_group("g1")
        self.obj.log_buffer = LogBuffer(100)
        self.obj.rate_limiter = MessageRateLimiter(passive_max=10)
        self.obj.moderation = main_mod.ModerationEngine()
        self.obj.evidence = None; self.obj.day_log = None
        self.obj._traffic = {}
        self.png = self.root / "pic.png"
        self.png.write_bytes(bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000a49444154789c6300010000050001"))

    async def asyncTearDown(self):
        self.tmp.cleanup()

    async def test_send_template_local_image(self):
        self.obj.store.set_template("group", "msg_mute_success", "image", "说明：{成员}",
                                    {"source": "local", "path": str(self.png)}, group_id="g1")
        ev = FakeEvent()
        used = await self.obj.send_template(ev, "msg_mute_success", {"user": "小明"})
        self.assertEqual(used, "image")
        comps = []
        for chain in ev.sent:
            comps.extend(getattr(chain, "chain", []) or [])
        self.assertTrue(any(type(c).__name__ == "Image" for c in comps), comps)

    async def test_send_template_html_render_substitutes_variables(self):
        seen = {}
        async def fake_render(tmpl, data, return_url=False, options=None, umo=None):
            seen["html"] = tmpl
            return str(self.png)
        self.obj.html_render = fake_render
        self.obj.store.set_template("group", "msg_mute_success", "image", "",
                                    {"source": "html", "html": "<b>{成员}</b> 在 {群名}"}, group_id="g1")
        ev = FakeEvent()
        used = await self.obj.send_template(ev, "msg_mute_success", {"user": "小明", "group": "测试群"})
        self.assertEqual(used, "image")
        self.assertIn("小明", seen["html"]); self.assertIn("测试群", seen["html"])

    async def test_client_media_upload_and_send(self):
        client = FakeClient()
        ok = await self.obj._send_template_media(client, "g1", {"source": "local", "path": str(self.png)},
                                                 {}, content="说明")
        self.assertTrue(ok)
        self.assertEqual(len(client.uploads), 1)
        self.assertTrue(client.uploads[0].get("file_data"))
        self.assertEqual(client.media[0][1], "FILEINFO1")
        self.assertEqual(client.media[0][2].get("content"), "说明")

    async def test_event_send_template_image_fallback_to_text(self):
        self.obj.store.set_template("group", "msg_mute_success", "image", "回退文字 {成员}",
                                    {"source": "local", "path": "not-exist.png"}, group_id="g1")
        client = FakeClient()
        orig = main_mod.get_qq_client
        main_mod.get_qq_client = lambda ctx, pid: client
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
        try:
            ok = await self.obj._event_send_template("g1", "", "msg_mute_success", {"user": "小明"})
        finally:
            main_mod.get_qq_client = orig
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
        self.assertTrue(ok)
        self.assertTrue(client.texts and "回退文字 小明" in client.texts[0], client.texts)


if __name__ == "__main__":
    unittest.main()
