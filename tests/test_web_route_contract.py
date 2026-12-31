"""单元测试：web route contract 相关测试。"""
import re, unittest
from pathlib import Path
from _util import QGM2, ROOT


class WebRouteContractTests(unittest.TestCase):
    def test_frontend_paths_registered(self):
        routes_src = (ROOT / "qgm2" / "adapters" / "web" / "routes.py").read_text(encoding="utf-8")
        js = (ROOT / "views" / "qgm2" / "app.js").read_text(encoding="utf-8")
        # literal apiGet('path') / apiPost('path') calls
        calls = re.findall(r"api(?:Get|Post)\(\s*['\"]([^'\"?]+)", js)
        missing = []
        removed_legacy = {"legacy", "migration/import", "migration/preview"}
        for path in sorted(set(calls)):
            # 1.x 迁移/legacy 兼容已移除；等待前端重写清除残留调用
            if path in removed_legacy:
                continue
            # route file registers f"{p}/<path>"
            frag = 'f"{p}/' + path + '"'
            if frag not in routes_src:
                missing.append(path)
        self.assertEqual(missing, [], f"frontend calls unregistered routes: {missing}")


if __name__ == "__main__":
    unittest.main()
