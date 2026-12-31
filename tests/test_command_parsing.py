"""单元测试：帮助文档命令参数解析（事件文本解析、禁言子命令/顺序）。"""
import unittest, sys
from pathlib import Path
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
import astrbot_plugin_qq_group_manager.main as main_mod


class _Ev:
    def __init__(self, text, mentions=None):
        self.message_str = text; self._mentions = mentions or []
        self.platform_id = "botA"
    def get_platform_id(self): return "botA"
    def get_sender_id(self): return "ADMIN1"


class CommandParsingTests(unittest.IsolatedAsyncioTestCase):
    async def test_event_subcmd_args_preserves_all_tokens(self):
        ev = _Ev("/群管 群规 添加 刷屏 | 连续刷无意义内容 | 10分钟")
        args = main_mod.QQGroupManagerPlugin._event_subcmd_args(ev, "群规")
        self.assertEqual(args, ["添加", "刷屏", "|", "连续刷无意义内容", "|", "10分钟"])

    async def test_mute_order_swapped_and_subcommands(self):
        obj = object.__new__(main_mod.QQGroupManagerPlugin)
        calls = {"mute": [], "unmute": []}
        async def fake_mute(ev, uid, mins, reason):
            calls["mute"].append((uid, mins, reason))
            if False: yield None
        async def fake_unmute(ev, uid):
            calls["unmute"].append(uid)
            if False: yield None
        obj._impl_cmd_mute = fake_mute; obj._impl_cmd_unmute = fake_unmute
        obj._extract_mentions = lambda ev: [{"id": "U1", "name": "独木舟"}]
        ev = _Ev("/群管 禁言 @独木舟 测试 10分钟")
        _ = [x async for x in obj.cmd_mute(ev)]
        self.assertEqual(calls["mute"][-1], ("U1", 10, "测试"))
        obj._extract_mentions = lambda ev: [{"id": "U1"}, {"id": "U2"}]
        ev2 = _Ev("/群管 禁言 解除 @a @b")
        _ = [x async for x in obj.cmd_mute(ev2)]
        self.assertEqual(calls["unmute"][-2:], ["U1", "U2"])
        ev3 = _Ev("/群管 禁言 名单")
        _ = [x async for x in obj.cmd_mute(ev3)]
        self.assertEqual(calls["mute"][-1][0], "名单")


class HelpTextTests(unittest.TestCase):
    def test_help_matches_registered_commands(self):
        from astrbot_plugin_qq_group_manager.qgm2.core.templates import DEFAULT_TEMPLATES
        h = DEFAULT_TEMPLATES["msg_help"]["default"]
        for k in ["审批", "禁言 名单", "解除", "审核 测试", "申诉 通过", "|我的|"]:
            self.assertIn(k, h)
        self.assertNotIn("群信息", h)
        self.assertNotIn("/群管 入群申请", h)


if __name__ == "__main__":
    unittest.main()
