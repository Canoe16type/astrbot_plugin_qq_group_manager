import unittest

from qgm.features.audit.media import extract_aux_media


class _Log:
    def warning(self, *a, **k): pass


class _Host:
    logger = _Log()


class File:
    path = "/data/temp/a.pdf"
    name = "a.pdf"
    size = 12


class Record:
    path = "/data/temp/a.wav"
    duration = 3


class _Obj:
    message = [File(), Record()]


class _Event:
    message_obj = _Obj()


class AuxMediaTest(unittest.TestCase):
    def test_file_and_record_extracted(self):
        out = extract_aux_media(_Host(), _Event())
        self.assertEqual(out["files"][0]["name"], "a.pdf")
        self.assertEqual(out["voices"][0]["duration"], 3)


if __name__ == "__main__":
    unittest.main()
