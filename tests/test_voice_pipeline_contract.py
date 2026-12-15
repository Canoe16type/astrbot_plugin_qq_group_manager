import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class VoicePipelineContractTest(unittest.TestCase):
    def test_main_has_stt_provider_method(self):
        tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
        names = set()
        for cls in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
            names |= {n.name for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        self.assertIn("_stt_provider_id", names)
        self.assertIn("_extract_aux_media", names)

    def test_service_calls_voice_and_file_processing(self):
        src = (ROOT / "qgm/features/audit/pipeline.py").read_text(encoding="utf-8")
        self.assertIn("attachments.extract_voices", src)
        self.assertIn("attachments.extract_files", src)


if __name__ == "__main__":
    unittest.main()
