"""单元测试：模板全变量模拟校验。"""
import re, unittest, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.core.templates import (
    DEFAULT_TEMPLATES, render_variables, expand_message_modules, template_meta,
)
from astrbot_plugin_qq_group_manager.qgm2.app.template_sending_mixin import TemplateSendingMixin


class _FakeStore:
    def __init__(self, rows): self.rows = rows
    def get_group(self, gid): return self.rows.get(gid)
class _FakeSelf(TemplateSendingMixin):
    def __init__(self, rows): self.store = _FakeStore(rows)


class TemplateVariableAuditTests(unittest.TestCase):
    def test_all_defaults_placeholders_have_sample_values_no_residue(self):
        keys = {k for v in DEFAULT_TEMPLATES.values() for k in re.findall(r"\{([^{}]+)\}", str(v.get("default") or ""))}
        self.assertTrue(keys)
        sample = {k: f"样例{k}" for k in keys}
        sample.update({"group": "测试群", "群名": "测试群", "user": "成员称呼", "成员": "成员称呼",
                       "username": "成员昵称", "成员昵称": "成员昵称", "avatar": "https://example.com/a.png",
                       "头像": "https://example.com/a.png", "at": '<qqbot-at-user id="T" />', "@成员": '<qqbot-at-user id="T" />',
                       "bot_name": "机器人昵称", "机器人昵称": "机器人昵称", "机器人名称": "机器人昵称",
                       "结果": "未违规", "action": "noop", "动作": "无", "记录ID": "1", "管理员": "网页管理员", "初步结论": "未发现违规"})
        issues = []
        for tk, tv in DEFAULT_TEMPLATES.items():
            txt = str(tv.get("default") or "")
            md = str(tv.get("type") or "text") == "markdown"
            out = render_variables(expand_message_modules(txt, sample, markdown=md), sample)
            left = re.findall(r"\{([^{}]+)\}", out)
            if left: issues.append((tk, "leftover", left))
            if "::" in out: issues.append((tk, "group_id_leak"))
            if "None" in out: issues.append((tk, "None_value"))
            if "<coroutine" in out: issues.append((tk, "coroutine"))
        self.assertEqual(issues, [])

    def test_group_display_name_prefers_valid_alias_then_remote_name(self):
        obj = _FakeSelf({
            "b::111": {"platform_id": "b", "alias": "b::111", "remote_name": "正确群名"},
            "b::222": {"platform_id": "b", "alias": "自定义群名", "remote_name": "QQ群名"},
            "b::333": {"platform_id": "b", "alias": "", "remote_name": ""},
        })
        self.assertEqual(obj._group_display_name("b::111"), "正确群名")
        self.assertEqual(obj._group_display_name("b::222"), "自定义群名")
        self.assertEqual(obj._group_display_name("b::333"), "本群")
        out = obj._with_group_vars({"group": "b::111", "user": "小明"}, "b::111")
        self.assertEqual(out["group"], "正确群名"); self.assertEqual(out["群名"], "正确群名")

    def test_markdown_vs_text_avatar_and_at(self):
        sample = {"avatar": "https://example.com/a.png", "at": '@小明'}
        md = render_variables(expand_message_modules("{头像} 欢迎 {@成员}", sample, markdown=True), sample)
        self.assertEqual(md, "![avatar #100px #100px](https://example.com/a.png) 欢迎 @小明")
        txt = render_variables(expand_message_modules("{头像} 欢迎 {@成员}", sample, markdown=False), sample)
        self.assertEqual(txt.strip(), "欢迎 @小明")

    def test_alias_only_template_vars_in_meta(self):
        m = template_meta("msg_report_pending_review")
        self.assertIn("记录ID", m["variables"])


if __name__ == "__main__":
    unittest.main()
