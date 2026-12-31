"""单元测试：QQ 事件钩子隔离。"""
import asyncio, types, unittest
from _util import ROOT, QGM2
import sys
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.adapters.astrbot import qq_events


class FakeMeta:
    def __init__(self, pid, name="qq_official"): self.id = pid; self.name = name
class FakeState:
    def __init__(self): self.parsers = {}; self.dispatched = []
    def _dispatch(self, kind, data):
        self.dispatched.append((kind, data))
        h = getattr(self.client, "on_" + kind, None)
        if h is not None:
            try:
                r = h(data)
                if asyncio.iscoroutine(r): asyncio.get_running_loop().create_task(r)
            except Exception: pass
class FakeClient:
    def __init__(self, state):
        self._connection = types.SimpleNamespace(state=state, _session_list=[])
        self.intents = 1
        self._active_websockets = set()
        state.client = self
class FakePlatform:
    def __init__(self, pid, state):
        self._meta = FakeMeta(pid); self.client = FakeClient(state)
    def meta(self): return self._meta
class FakePlugin:
    def __init__(self, allowed, name):
        self.allowed = allowed; self.name = name; self.events = []; self.logs = []; self.profiles = []
    def _is_plugin_allowed_for_platform(self, pid): return pid in self.allowed
    def _capture_profile_from_raw(self, payload, pid): self.profiles.append((payload, pid))
    async def _qgm_on_qq_event(self, kind, data, pid): self.events.append((kind, data, pid))
    def _log(self, level, module, message, **kw): self.logs.append((level, module, message))


class HookIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        qq_events._INSTALLED.clear()

    async def test_chain_keeps_v1_parser_and_handler_and_skips_disabled_instance(self):
        # 模拟 v1 插件已经安装了 parser + client handler
        st1 = FakeState(); p1 = FakePlatform("bot1", st1); v1_calls = []
        async def v1_handler(data):
            v1_calls.append(data)
        p1.client.on_group_member_add = v1_handler
        def v1_parser(self_state, payload):
            self_state._dispatch("group_member_add", payload.get("d", {}))
        st1.parsers["group_member_add"] = types.MethodType(v1_parser, st1)
        st2 = FakeState(); p2 = FakePlatform("bot2", st2)  # 未启用本插件
        ctx = types.SimpleNamespace(platform_manager=types.SimpleNamespace(platform_insts=[p1, p2]))
        v2 = FakePlugin({"bot1"}, "v2")
        n = qq_events.install_qq_event_support(v2, ctx)
        self.assertEqual(n, 1)
        # 未启用实例完全没被改
        self.assertEqual(st2.parsers, {})
        self.assertFalse(hasattr(p2.client, "on_group_member_add"))
        # v1 parser 仍被调用，且事件同时到 v1 handler 与 v2 handler
        st1.parsers["group_member_add"]({"id": "e1", "d": {"group_openid": "g1", "member_openid": "u1"}})
        await asyncio.sleep(0)
        self.assertEqual(len(v1_calls), 1)
        self.assertEqual(len(v2.events), 1)
        self.assertEqual(v2.events[0][0], "group_member_add")
        # 重复安装（模拟 v2 重载）：不叠加调用次数，且 holder 指向新实例
        qq_events.install_qq_event_support(v2, ctx)
        v2b = FakePlugin({"bot1"}, "v2b")
        qq_events.install_qq_event_support(v2b, ctx)
        st1.parsers["group_member_add"]({"id": "e2", "d": {"group_openid": "g1", "member_openid": "u2"}})
        await asyncio.sleep(0)
        self.assertEqual(len(v1_calls), 2)
        self.assertEqual(len(v2.events), 1)  # 旧实例不再被调用
        self.assertEqual(len(v2b.events), 1)
        # 卸载恢复 v1 原 parser / handler
        qq_events.uninstall_qq_event_support()
        self.assertIs(st1.parsers["group_member_add"].__self__, st1)
        st1.parsers["group_member_add"]({"id": "e3", "d": {"group_openid": "g1", "member_openid": "u3"}})
        await asyncio.sleep(0)
        self.assertEqual(len(v1_calls), 3)
        self.assertEqual(len(v2b.events), 1)

    async def test_group_message_parser_chains_original_and_captures_profile_only_enabled(self):
        st = FakeState(); pf = FakePlatform("b", st); native = []
        def native_parser(self_state, payload): native.append(payload)
        st.parsers["group_at_message_create"] = types.MethodType(native_parser, st)
        st2 = FakeState(); pf2 = FakePlatform("off", st2); native2 = []
        st2.parsers["group_at_message_create"] = types.MethodType(lambda self_state, payload: native2.append(payload), st2)
        ctx = types.SimpleNamespace(platform_manager=types.SimpleNamespace(platform_insts=[pf, pf2]))
        v2 = FakePlugin({"b"}, "v2")
        qq_events.install_qq_event_support(v2, ctx)
        payload = {"author": {"member_openid": "u1", "username": "小明", "avatar": "https://a"}, "group_openid": "g1"}
        st.parsers["group_at_message_create"](payload)
        st2.parsers["group_at_message_create"](payload)
        self.assertEqual(native, [payload])
        self.assertEqual(native2, [payload])
        self.assertEqual(len(v2.profiles), 1)
        # 未启用实例的 parser 未被包装
        self.assertFalse(getattr(getattr(st2.parsers["group_at_message_create"], "__func__", st2.parsers["group_at_message_create"]), "__qgm2_parser__", False))

    async def test_unloaded_plugin_installs_nothing_and_returns_early(self):
        st = FakeState(); pf = FakePlatform("b", st)
        ctx = types.SimpleNamespace(platform_manager=types.SimpleNamespace(platform_insts=[pf]))
        v2 = FakePlugin({"b"}, "v2"); v2._unloaded = True
        n = qq_events.install_qq_event_support(v2, ctx)
        self.assertEqual(n, 0)
        self.assertEqual(st.parsers, {})
        self.assertFalse(hasattr(pf.client, "on_group_member_add"))

    async def test_terminate_cancels_retry_install_and_sets_unloaded(self):
        import ast, inspect
        from astrbot_plugin_qq_group_manager.main import QQGroupManagerPlugin
        src = inspect.getsource(QQGroupManagerPlugin.terminate)
        self.assertIn("_unloaded = True", src)
        self.assertIn("_task_qq_install", src)
        self.assertIn("uninstall_qq_event_support()", src)

    async def test_native_group_add_robot_chains_v1_handler(self):
        st = FakeState(); pf = FakePlatform("b", st); calls = []
        async def v1_obj(data): calls.append(("v1", data))
        pf.client.on_group_add_robot = v1_obj
        ctx = types.SimpleNamespace(platform_manager=types.SimpleNamespace(platform_insts=[pf]))
        v2 = FakePlugin({"b"}, "v2")
        qq_events.install_qq_event_support(v2, ctx)
        await pf.client.on_group_add_robot({"group_openid": "g1"})
        self.assertEqual(calls, [("v1", {"group_openid": "g1"})])
        self.assertEqual(v2.events[0][0], "group_add_robot")


if __name__ == "__main__":
    unittest.main()
