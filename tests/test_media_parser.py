"""单元测试：media parser 相关测试。"""
import io, zipfile, unittest
from _util import QGM2
from core.media_parser import extract_file_text


class MediaParserTests(unittest.TestCase):
    def test_text_and_limits(self):
        self.assertEqual(extract_file_text("a.txt", "你好".encode()), "你好")
        with self.assertRaises(ValueError): extract_file_text("a.txt", b"x" * 101, max_bytes=100)
        with self.assertRaises(ValueError): extract_file_text("a.pdf", b"x")

    def test_docx_xlsx_stdlib(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("word/document.xml", "<w:document xmlns:w='x'><w:body>Hello</w:body></w:document>")
        self.assertIn("Hello", extract_file_text("a.docx", b.getvalue()))
        b2 = io.BytesIO()
        with zipfile.ZipFile(b2, "w") as z:
            z.writestr("xl/sharedStrings.xml", "<sst xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'><si><t>Cell</t></si></sst>")
            z.writestr("xl/worksheets/sheet1.xml", "<worksheet xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'><sheetData><row><c><v>1</v></c></row></sheetData></worksheet>")
        self.assertIn("Cell", extract_file_text("a.xlsx", b2.getvalue()))


if __name__ == "__main__":
    unittest.main()
