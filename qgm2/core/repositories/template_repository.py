"""消息模板 repository：模板读取、覆盖、重置与默认模板回退。"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from ..scope import make_scope, split_scope
from ..moderation import normalize_text
from ..templates import DEFAULT_TEMPLATES, default_content, default_format, validate_template_fields, template_meta

SCHEMA_VERSION = 2


class TemplateRepository:
    """类 TemplateRepository：template_repository 模块的数据/业务对象。"""
    def _template_row(self, scope: str, group_id: str, key: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM templates WHERE scope = ? AND group_id = ? AND key = ?",
                (scope, group_id, key),
            ).fetchone()
        if not row:
            return None
        try:
            image = json.loads(row["image_json"])
        except Exception:
            image = {}
        return {"scope": row["scope"], "group_id": row["group_id"], "key": row["key"],
                "type": row["type"], "content": row["content"], "image": image}
    def resolve_template(self, key: str, group_id: str = "") -> dict:
        if key not in DEFAULT_TEMPLATES:
            raise KeyError(f"unknown template key: {key}")
        base = {"key": key, "scope": "builtin", "type": default_format(key)["type"],
                "content": default_content(key), "image": default_format(key)["image"],
                **template_meta(key)}
        global_row = self._template_row("global", "", key)
        if global_row:
            base = {**base, **global_row, "scope": "global"}
        if group_id:
            group_row = self._template_row("group", str(group_id), key)
            if group_row:
                base = {**base, **group_row, "scope": "group"}
        return base
    def list_templates(self, group_id: str = "") -> list[dict]:
        return [self.resolve_template(k, group_id) for k in sorted(DEFAULT_TEMPLATES)]
    def set_template(self, scope: str, key: str, kind: str, content: str,
                     image: dict | None = None, group_id: str = "") -> dict:
        if key not in DEFAULT_TEMPLATES:
            raise KeyError(f"unknown template key: {key}")
        if scope not in {"global", "group"}:
            raise ValueError("scope must be global or group")
        if scope == "global":
            group_id = ""
        elif not group_id:
            raise ValueError("group_id is required for group template")
        clean = validate_template_fields(kind, content, image)
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO templates(scope, group_id, key, type, content, image_json, updated_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?) ON CONFLICT(scope, group_id, key) DO UPDATE SET "
                "type=excluded.type, content=excluded.content, image_json=excluded.image_json, updated_at=excluded.updated_at",
                (scope, str(group_id), key, clean["type"], clean["content"],
                 json.dumps(clean["image"], ensure_ascii=False), now),
            )
            conn.commit()
        return self.resolve_template(key, group_id if scope == "group" else "")
    def reset_template(self, scope: str, key: str, group_id: str = "") -> None:
        if scope not in {"global", "group"}:
            raise ValueError("scope must be global or group")
        gid = "" if scope == "global" else str(group_id)
        with self._connect() as conn:
            conn.execute("DELETE FROM templates WHERE scope = ? AND group_id = ? AND key = ?", (scope, gid, key))
            conn.commit()
