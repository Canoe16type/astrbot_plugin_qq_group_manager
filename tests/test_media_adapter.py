"""单元测试：媒体适配/下载/解析。"""
import unittest
from _util import QGM2, ROOT
import sys
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.adapters.astrbot.media import extract_attachments


class MediaAdapterTests(unittest.TestCase):
    def test_extract_image_file_record(self):
        class T: pass
        class C:
            def __init__(self, cname, **kw):
                self.type = type("T", (), {"name": cname})()
                for k, v in kw.items(): setattr(self, k, v)
        class Ev:
            message_obj = type("M", (), {"message": [C("Image", url="https://img.example/x.png"),
                                                       C("File", url="https://f.example/x.docx", name="a.docx", file_=""),
                                                       C("Record", url="https://v.example/x.wav", path="")]})()
        rows = extract_attachments(Ev())
        self.assertEqual([r.kind for r in rows], ["image", "file", "voice"])
        self.assertEqual(rows[1].name, "a.docx")


if __name__ == "__main__":
    unittest.main()
