import io
import unittest
import zipfile

from qgm.features.audit.attachments import _parse_bytes


class OfficeTextTest(unittest.TestCase):
    def test_docx_standard_library(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("word/document.xml",
                       '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                       '<w:body><w:p><w:r><w:t>违规内容</w:t></w:r></w:p></w:body></w:document>')
        self.assertIn("违规内容", _parse_bytes(b.getvalue(), ".docx", 20))

    def test_xlsx_shared_strings(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("xl/sharedStrings.xml",
                       '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>广告</t></si></sst>')
            z.writestr("xl/worksheets/sheet1.xml",
                       '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                       '<row><c t="s"><v>0</v></c></row></sheetData></worksheet>')
        self.assertIn("广告", _parse_bytes(b.getvalue(), ".xlsx", 20))


if __name__ == "__main__":
    unittest.main()
