"""单元测试：AstrBot 入口装饰器。"""
import ast, unittest
from _util import ROOT, QGM2


class EntryDecoratorTests(unittest.TestCase):
    """静态兜底：AstrBot 入口方法不能丢装饰器（重构 main.py 时曾丢过群消息/按钮入口）。"""

    def test_required_astrbot_decorators_exist(self):
        src = (ROOT / "main.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "QQGroupManagerPlugin")
        methods = {m.name: m for m in cls.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))}
        self.assertIn("on_group_message", methods)
        self.assertIn("on_qgm2_button", methods)
        for name, needle in (("on_group_message", "event_message_type"), ("on_qgm2_button", "button_action")):
            decos = " ".join(ast.unparse(d) for d in methods[name].decorator_list)
            self.assertIn(needle, decos, f"{name} 缺少 {needle} 装饰器")
        self.assertIn("command_group", " ".join(ast.unparse(d) for d in methods["qgm2_group"].decorator_list))


if __name__ == "__main__":
    unittest.main()
