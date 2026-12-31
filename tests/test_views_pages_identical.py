"""单元测试：AstrBot 4.30 views 与 4.26 pages 页面兼容目录必须逐文件一致。"""
import hashlib, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]


def _digests(root: Path) -> dict:
    out = {}
    for p in root.rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc"):
            out[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


class ViewsPagesIdenticalTests(unittest.TestCase):
    def test_views_and_pages_are_identical(self):
        views = _digests(ROOT / "views" / "qgm2")
        pages = _digests(ROOT / "pages" / "qgm2")
        self.assertTrue(views and pages)
        self.assertEqual(sorted(views.keys()), sorted(pages.keys()), "views/qgm2 与 pages/qgm2 文件列表不一致")
        diff = [k for k in views if views[k] != pages.get(k)]
        self.assertEqual(diff, [], f"views/qgm2 与 pages/qgm2 内容不一致: {diff}")


if __name__ == "__main__":
    unittest.main()
