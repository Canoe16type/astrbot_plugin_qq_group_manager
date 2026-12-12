"""Web API 跨群参数必须被插件层拒绝。"""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent.parent))

from plugins.astrbot_plugin_qq_group_manager import moderation as _moderation
sys.modules.setdefault("moderation", _moderation)
from plugins.astrbot_plugin_qq_group_manager.qgm.features.audit import web as audit_web
from plugins.astrbot_plugin_qq_group_manager.qgm.features.members import web as members_web


class _Host:
    def __init__(self):
        self.mod = SimpleNamespace(
            get_verdict=lambda vid: {"id": vid, "group": "bad-group", "target": "u1"},
        )

    def _bind_log_group(self, _group):
        return None

    def _web_group_allowed(self, group):
        return group == "ok-group"


def _request(query=None, payload=None):
    async def _json(default=None):
        return payload or {}
    return SimpleNamespace(query=query or {}, json=_json)


def _response():
    return lambda data, **kw: {"data": data, "status": kw.get("status_code", 200)}


class WebGroupAclTest(unittest.TestCase):
    def test_members_rejoin_rejects_foreign_group(self):
        with patch.object(members_web, "request", _request({"group": "bad-group"})), \
             patch.object(members_web, "json_response", _response()):
            r = asyncio.run(members_web.web_members_rejoin(_Host()))
        self.assertEqual(r["status"], 403)

    def test_rejoin_save_rejects_foreign_group(self):
        with patch.object(members_web, "request", _request(payload={"group": "bad-group", "enabled": True})), \
             patch.object(members_web, "json_response", _response()):
            r = asyncio.run(members_web.web_members_rejoin_save(_Host()))
        self.assertEqual(r["status"], 403)



    def test_mod_detail_rejects_foreign_group(self):
        with patch.object(audit_web, "request", _request({"group": "bad-group"})), \
             patch.object(audit_web, "json_response", _response()):
            r = asyncio.run(audit_web.web_mod_detail(_Host()))
        self.assertEqual(r["status"], 403)

    def test_verdict_revoke_rejects_foreign_group(self):
        with patch.object(audit_web, "request", _request(payload={"id": 1})), \
             patch.object(audit_web, "json_response", _response()):
            r = asyncio.run(audit_web.web_mod_verdicts_revoke(_Host()))
        self.assertEqual(r["status"], 403)


    def test_verdict_list_rejects_foreign_group(self):
        with patch.object(audit_web, "request", _request({"group": "bad-group"})), \
             patch.object(audit_web, "json_response", _response()):
            r = asyncio.run(audit_web.web_mod_verdicts(_Host()))
        self.assertEqual(r["status"], 403)

    def test_feedback_rejects_foreign_group(self):
        with patch.object(audit_web, "request", _request(payload={"id": 1, "label": "x"})), \
             patch.object(audit_web, "json_response", _response()):
            r = asyncio.run(audit_web.web_mod_feedback(_Host()))
        self.assertEqual(r["status"], 403)


    def test_verdict_export_rejects_foreign_group(self):
        with patch.object(audit_web, "request", _request({"group": "bad-group"})), \
             patch.object(audit_web, "json_response", _response()):
            r = asyncio.run(audit_web.web_mod_verdicts_export(_Host()))
        self.assertEqual(r["status"], 403)

    def test_verdict_clear_rejects_foreign_group(self):
        with patch.object(audit_web, "request", _request(payload={"group": "bad-group"})), \
             patch.object(audit_web, "json_response", _response()):
            r = asyncio.run(audit_web.web_mod_verdicts_clear(_Host()))
        self.assertEqual(r["status"], 403)

if __name__ == "__main__":
    unittest.main()
