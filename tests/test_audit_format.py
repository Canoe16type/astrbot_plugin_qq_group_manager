import unittest

from qgm.features.audit import format as audit_format


class AuditFormatTest(unittest.TestCase):
    def test_is_punishable(self):
        self.assertTrue(audit_format.is_punishable({"violation": True, "executed": True}))
        self.assertTrue(audit_format.is_punishable({"violation": True, "action": "warn"}))
        self.assertFalse(audit_format.is_punishable({"violation": True, "revoked": True}))
        self.assertFalse(audit_format.is_punishable({"violation": False, "executed": True}))

    def test_punish_text(self):
        def dur(s):
            return f"{s}s"
        self.assertEqual(audit_format.punish_text({"action": "mute", "ban_seconds": 60, "id": 1}, dur), "禁言 60s（记录 #1）")
        self.assertEqual(audit_format.punish_text({"action": "warn", "id": 2}, dur), "警告（记录 #2）")


if __name__ == "__main__":
    unittest.main()
