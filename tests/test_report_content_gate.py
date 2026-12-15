import unittest

from qgm.features.audit.content import has_report_content


class ReportContentGateTest(unittest.TestCase):
    def test_plain_text_is_content(self):
        self.assertTrue(has_report_content({"text": "hi"}))

    def test_voice_only_is_content(self):
        self.assertTrue(has_report_content({"text": "", "voices": [{"url": "x"}]}))

    def test_file_only_is_content(self):
        self.assertTrue(has_report_content({"text": "", "files": [{"url": "x"}]}))

    def test_empty_is_not_content(self):
        self.assertFalse(has_report_content({"text": "", "images": []}))


if __name__ == "__main__":
    unittest.main()
