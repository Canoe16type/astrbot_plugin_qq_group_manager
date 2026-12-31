"""单元测试：Web 路由注册。"""
import re
import unittest
from _util import QGM2, ROOT
import sys
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.adapters.web.routes import register_routes


class FakeCtx:
    def __init__(self): self.registered = []
    def register_web_api(self, path, handler, methods, desc):
        self.registered.append((path, handler, methods, desc))


class RoutesRegisterTests(unittest.TestCase):
    def test_register_routes_no_error(self):
        class Host:
            def __getattr__(self, name):
                async def _h(*a, **k): return None
                return _h
            def _log(self, *a, **k): pass
        ctx = FakeCtx()
        class H2(Host): pass
        H2.context = ctx
        register_routes(H2(), "astrbot_plugin_qq_group_manager")
        paths = [x[0] for x in ctx.registered]
        self.assertGreater(len(paths), 20)
        self.assertTrue(any(p.endswith('/logs/stream') for p in paths))
        self.assertTrue(any(p.endswith('/stats/overview') for p in paths))

    def test_every_registered_handler_is_defined(self):
        routes_src = (ROOT / "qgm2" / "adapters" / "web" / "routes.py").read_text(encoding="utf-8")
        main_src = (ROOT / "main.py").read_text(encoding="utf-8")
        web_src = (ROOT / "qgm2" / "interfaces" / "astrbot" / "web_handlers.py").read_text(encoding="utf-8")
        handlers = set(re.findall(r"host\.(web_[A-Za-z0-9_]+)", routes_src))
        defined = set(re.findall(r"async def (web_[A-Za-z0-9_]+)", main_src + "\n" + web_src))
        self.assertEqual(sorted(handlers - defined), [], "routes reference undefined handlers")


if __name__ == "__main__":
    unittest.main()
