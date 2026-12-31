"""单元测试：群主 openid 保存与默认管理提醒名单。"""
import tempfile, unittest, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.core.common import extract_group_owner
from astrbot_plugin_qq_group_manager.qgm2.core.storage import SQLiteStore


class GroupOwnerTests(unittest.TestCase):
    def test_extract_owner_variants(self):
        self.assertEqual(extract_group_owner({"group_owner": "O1"}), "O1")
        self.assertEqual(extract_group_owner({"owner_openid": "O2"}), "O2")
        self.assertEqual(extract_group_owner({"owner": {"member_openid": "O3"}}), "O3")
        self.assertEqual(extract_group_owner({"owner": {"id": "O4"}}), "O4")
        self.assertEqual(extract_group_owner({}), "")

    def test_owner_stored_and_default_in_reminder_admins(self):
        with tempfile.TemporaryDirectory() as td:
            st = SQLiteStore(Path(td) / "q.db"); st.init()
            gid = "botA::AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
            st.ensure_group(gid, alias="示例群", platform_id="botA")
            st.set_group_owner(gid, "OWNER1")
            self.assertEqual(st.get_group_owner(gid), "OWNER1")
            # 空值不覆盖
            st.set_group_owner(gid, "")
            self.assertEqual(st.get_group_owner(gid), "OWNER1")
            st.add_admin(gid, "ADMIN1", "admin")
            st.add_admin(gid, "OWNER1", "admin")  # 重复登记也应去重
            rows = st.list_reminder_admins(gid)
            ids = [(r["user_id"], r["role"]) for r in rows]
            self.assertEqual(ids, [("OWNER1", "owner"), ("ADMIN1", "admin")])
            self.assertTrue(rows[0].get("implicit"))


if __name__ == "__main__":
    unittest.main()
