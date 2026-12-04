from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ViewParityTest(unittest.TestCase):
    def test_pages_and_views_are_identical(self):
        pages = ROOT / "pages" / "dashboard"
        views = ROOT / "views" / "qq_group_manager"
        page_files = {p.relative_to(pages): p.read_bytes() for p in pages.rglob("*") if p.is_file()}
        view_files = {p.relative_to(views): p.read_bytes() for p in views.rglob("*") if p.is_file()}
        self.assertEqual(page_files, view_files)


if __name__ == "__main__":
    unittest.main()
