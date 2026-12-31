"""群与管理员 repository：群记录、日流量、入群申请、管理员名单。"""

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


class GroupRepository:
    """类 GroupRepository：group_repository 模块的数据/业务对象。"""
    def add_traffic(self, group_id: str, day: str, count: int = 1) -> None:
        with self._connect() as conn:
            conn.execute("INSERT INTO daily_traffic(group_id, day, messages) VALUES(?,?,?) ON CONFLICT(group_id, day) DO UPDATE SET messages=messages+excluded.messages",
                         (str(group_id), str(day), int(count)))
            conn.commit()
    def save_join_requests(self, group_id: str, rows: list[dict]) -> int:
        now = time.time(); n = 0
        with self._connect() as conn:
            for row in rows:
                oid = str(row.get("member_openid") or "")
                if not oid: continue
                conn.execute("INSERT INTO join_requests(group_id, member_openid, username, verify_info, risk_tips, status, raw_json, updated_at) VALUES(?,?,?,?,?, 'pending', ?, ?) "
                             "ON CONFLICT(group_id, member_openid) DO UPDATE SET username=excluded.username, verify_info=excluded.verify_info, risk_tips=excluded.risk_tips, raw_json=excluded.raw_json, status='pending', notified=0, updated_at=excluded.updated_at",
                             (str(group_id), oid, str(row.get("username") or ""), str(row.get("verify_info") or ""), str(row.get("risk_tips") or ""), json.dumps(row, ensure_ascii=False)[:20000], now))
                n += 1
            conn.commit()
        return n
    def list_join_requests(self, group_id: str, status: str = "pending") -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT group_id, member_openid, username, verify_info, risk_tips, status, updated_at FROM join_requests WHERE group_id=? AND status=? ORDER BY updated_at DESC", (str(group_id), status)).fetchall()
        return [dict(r) for r in rows]
    def get_join_request_raw(self, group_id: str, member_openid: str) -> dict:
        with self._connect() as conn:
            row = conn.execute("SELECT raw_json FROM join_requests WHERE group_id=? AND member_openid=?",
                               (str(group_id), str(member_openid))).fetchone()
        if not row:
            return {}
        try:
            data = json.loads(row["raw_json"] or "{}")
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    def save_recent_message(self, group_id: str, rec: dict) -> None:
        """持久化最近消息摘要（用于引用反查发送者，跨插件重载保留；每群保留最近 80 条）。"""
        gid = self.canonical_gid(group_id)
        mid = str(rec.get("id") or rec.get("message_id") or "")
        if not gid or not mid: return
        try:
            with self._connect() as conn:
                conn.execute("INSERT OR REPLACE INTO recent_messages(group_id,msg_id,sender,sender_name,text,images_json,files_json,voices_json,file_names_json,ts) VALUES(?,?,?,?,?,?,?,?,?,?)",
                             (gid, mid, str(rec.get("sender") or ""), str(rec.get("sender_name") or ""), str(rec.get("text") or ""),
                              json.dumps(rec.get("images") or [], ensure_ascii=False), json.dumps(rec.get("files") or [], ensure_ascii=False),
                              json.dumps(rec.get("voices") or [], ensure_ascii=False), json.dumps(rec.get("file_names") or {}, ensure_ascii=False),
                              float(rec.get("ts") or time.time())))
                conn.execute("DELETE FROM recent_messages WHERE group_id=? AND msg_id NOT IN (SELECT msg_id FROM recent_messages WHERE group_id=? ORDER BY ts DESC LIMIT 80)", (gid, gid))
                conn.commit()
        except Exception:
            pass

    def find_recent_by_kind(self, group_id: str, kind: str = "voices", max_age: float = 600) -> dict | None:
        """按媒体类型兜底查找最近一条消息（QQ 引用的媒体 URL 与原消息 URL 可能不同，无法精确匹配时使用）。"""
        col = {"images": "images_json", "files": "files_json", "voices": "voices_json"}.get(str(kind))
        if not col: return None
        gid = self.canonical_gid(group_id)
        try:
            with self._connect() as conn:
                rows = conn.execute(f"SELECT * FROM recent_messages WHERE group_id=? AND ts>=? AND {col} NOT IN ('[]','','null') ORDER BY ts DESC LIMIT 20",
                                    (gid, time.time() - max_age)).fetchall()
            for r in rows:
                d = dict(r)
                try: imgs = json.loads(d.get("images_json") or "[]")
                except Exception: imgs = []
                try: files = json.loads(d.get("files_json") or "[]")
                except Exception: files = []
                try: voices = json.loads(d.get("voices_json") or "[]")
                except Exception: voices = []
                try: fnames = json.loads(d.get("file_names_json") or "{}")
                except Exception: fnames = {}
                arr = {"images": imgs, "files": files, "voices": voices}[kind]
                if arr:
                    return {"resolved": True, "text": str(d.get("text") or ""), "user_id": str(d.get("sender") or ""),
                            "username": str(d.get("sender_name") or ""), "message_id": str(d.get("msg_id") or ""),
                            "images": imgs, "files": files, "voices": voices, "file_names": fnames, "source": "kind_cache"}
            return None
        except Exception:
            return None

    def find_recent_by_media(self, group_id: str, urls: list | None = None, names: list | None = None, max_age: float = 86400 * 7) -> dict | None:
        """按媒体 URL 集合或原始文件名反查最近消息（去除 query 比较）。"""
        gid = self.canonical_gid(group_id)
        want_urls = {str(u).split("?")[0] for u in (urls or []) if str(u or "").strip()}
        want_names = {str(n).strip() for n in (names or []) if str(n or "").strip()}
        try:
            with self._connect() as conn:
                rows = conn.execute("SELECT * FROM recent_messages WHERE group_id=? AND ts>=? ORDER BY ts DESC LIMIT 120",
                                    (gid, time.time() - max_age)).fetchall()
            for r in rows:
                d = dict(r)
                try: imgs = json.loads(d.get("images_json") or "[]")
                except Exception: imgs = []
                try: files = json.loads(d.get("files_json") or "[]")
                except Exception: files = []
                try: voices = json.loads(d.get("voices_json") or "[]")
                except Exception: voices = []
                try: fnames = json.loads(d.get("file_names_json") or "{}")
                except Exception: fnames = {}
                rurls = {str(u).split("?")[0] for u in (imgs + files + voices) if str(u or "").strip()}
                rnames = {str(n).strip() for n in (fnames.values() if isinstance(fnames, dict) else []) if str(n or "").strip()}
                if (want_urls and (want_urls & rurls)) or (want_names and (want_names & rnames)):
                    return {"resolved": True, "text": str(d.get("text") or ""), "user_id": str(d.get("sender") or ""),
                            "username": str(d.get("sender_name") or ""), "message_id": str(d.get("msg_id") or ""),
                            "images": imgs, "files": files, "voices": voices, "file_names": fnames, "source": "db_cache"}
            return None
        except Exception:
            return None

    def mark_join_request_notified(self, group_id: str, member_openid: str) -> bool:
        """标记入群申请已发送群通知；发送失败保持 0 以便下轮轮询重试。"""
        gid = self.canonical_gid(group_id)
        with self._connect() as conn:
            cur = conn.execute("UPDATE join_requests SET notified=1 WHERE group_id=? AND member_openid=? AND status='pending'",
                               (gid, str(member_openid or "")))
            conn.commit(); return cur.rowcount > 0

    def set_join_request_status(self, group_id: str, member_openid: str, status: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("UPDATE join_requests SET status=?, updated_at=? WHERE group_id=? AND member_openid=?", (status, time.time(), str(group_id), str(member_openid)))
            conn.commit(); return cur.rowcount > 0
    def add_admin(self, group_id: str, user_id: str, role: str = "admin") -> None:
        group_id = self.canonical_gid(group_id)
        with self._connect() as conn:
            conn.execute("INSERT OR REPLACE INTO admins(group_id, user_id, role) VALUES(?,?,?)",
                         (str(group_id), str(user_id), str(role)[:30])); conn.commit()
    def remove_admin(self, group_id: str, user_id: str) -> bool:
        group_id = self.canonical_gid(group_id)
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM admins WHERE group_id=? AND user_id=?", (str(group_id), str(user_id)))
            conn.commit(); return cur.rowcount > 0
    def set_group_owner(self, group_id: str, owner_openid: str) -> None:
        """保存群主 openid（来自 QQ 群信息接口）；空值不覆盖已有值。"""
        gid = self.canonical_gid(group_id); owner = str(owner_openid or "").strip()
        if not gid or not owner: return
        with self._connect() as conn:
            conn.execute("UPDATE groups SET owner_openid=? WHERE group_id=?", (owner, gid)); conn.commit()

    def get_group_owner(self, group_id: str) -> str:
        try:
            row = self.get_group(group_id) or {}
            return str(row.get("owner_openid") or "").strip()
        except Exception:
            return ""

    def list_reminder_admins(self, group_id: str) -> list[dict]:
        """管理提醒名单：已登记管理员 ∪ 群主（群主默认包含，role=owner 且 implicit=True）。"""
        gid = self.canonical_gid(group_id)
        rows = self.list_admins(gid)
        owner = self.get_group_owner(gid)
        out = []
        if owner:
            out.append({"group_id": gid, "user_id": owner, "role": "owner", "implicit": True})
        for r in rows:
            uid = str((r or {}).get("user_id") or "")
            if not uid or uid == owner: continue
            out.append(r)
        return out

    def list_admins(self, group_id: str) -> list[dict]:
        group_id = self.canonical_gid(group_id)
        with self._connect() as conn:
            rows = conn.execute("SELECT group_id, user_id, role FROM admins WHERE group_id=? ORDER BY user_id", (str(group_id),)).fetchall()
        return [dict(r) for r in rows]
    def canonical_gid(self, group_id: str) -> str:
        gid = str(group_id or "")
        if not gid or "::" in gid: return gid
        with self._connect() as conn:
            row = conn.execute("SELECT group_id FROM groups WHERE raw_group_id=? ORDER BY updated_at LIMIT 1", (gid,)).fetchone()
        return str(row["group_id"]) if row else gid
    def ensure_group(self, group_id: str, alias: str = "", platform_id: str = "") -> None:
        pid, raw = split_scope(group_id)
        pid = str(platform_id or pid or "").strip()
        raw = str(raw or group_id).strip()
        if not raw: return
        scope = make_scope(pid, raw) if pid else raw
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with self._connect() as conn:
            if not pid:
                row = conn.execute("SELECT group_id, raw_group_id FROM groups WHERE raw_group_id=? OR group_id=? ORDER BY updated_at LIMIT 1", (raw, raw)).fetchone()
                if row:
                    scope = str(row["group_id"])
            else:
                # upgrade a legacy raw-only row to composite scope in place
                exists_target = conn.execute("SELECT 1 FROM groups WHERE group_id=?", (scope,)).fetchone()
                if not exists_target:
                    legacy = conn.execute("SELECT group_id FROM groups WHERE group_id=? AND raw_group_id=?", (raw, raw)).fetchone()
                    if legacy:
                        conn.execute("UPDATE groups SET group_id=?, platform_id=?, raw_group_id=? WHERE group_id=?", (scope, pid, raw, raw))
                        for tbl in ("group_settings","members","rules","join_requests","verdicts","penalties","appeals","evidence","daily_traffic","templates","admins"):
                            try: conn.execute(f"UPDATE {tbl} SET group_id=? WHERE group_id=?", (scope, raw))
                            except Exception: pass
            conn.execute(
                "INSERT INTO groups(group_id, alias, enabled, updated_at, platform_id, raw_group_id) "
                "VALUES(?, ?, 1, ?, ?, ?) ON CONFLICT(group_id) DO UPDATE SET "
                "alias = CASE WHEN groups.alias = '' AND ? <> '' THEN ? ELSE groups.alias END, "
                "platform_id = CASE WHEN ? <> '' THEN ? ELSE groups.platform_id END, "
                "raw_group_id = CASE WHEN ? <> '' THEN ? ELSE groups.raw_group_id END",
                (scope, str(alias or "")[:120], now, pid, raw, str(alias or "")[:120], str(alias or "")[:120],
                 pid, pid, raw, raw),
            )
            conn.commit()
    def get_group(self, group_id: str) -> dict | None:
        gid = str(group_id)
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM groups WHERE group_id=?", (gid,)).fetchone()
            if row is None and "::" not in gid:
                row = conn.execute("SELECT * FROM groups WHERE raw_group_id=? ORDER BY updated_at LIMIT 1", (gid,)).fetchone()
        return dict(row) if row else None
    def list_groups(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM groups ORDER BY updated_at DESC, group_id").fetchall()
        return [dict(r) for r in rows]
    def rename_group(self, group_id: str, alias: str) -> bool:
        gid = self.canonical_gid(group_id)
        with self._connect() as conn:
            cur = conn.execute("UPDATE groups SET alias=?, updated_at=? WHERE group_id=?",
                               (str(alias or "")[:120], time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), gid))
            conn.commit(); return cur.rowcount > 0
    def set_group_enabled(self, group_id: str, enabled: bool) -> bool:
        gid = self.canonical_gid(group_id)
        with self._connect() as conn:
            cur = conn.execute("UPDATE groups SET enabled=?, updated_at=? WHERE group_id=?",
                               (1 if enabled else 0, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), gid))
            conn.commit(); return cur.rowcount > 0
    def set_group_remote_name(self, group_id: str, name: str) -> bool:
        gid = self.canonical_gid(group_id)
        with self._connect() as conn:
            cur = conn.execute("UPDATE groups SET remote_name=? WHERE group_id=?", (str(name or "")[:120], gid))
            conn.commit(); return cur.rowcount > 0
    def purge_group(self, group_id: str) -> dict:
        """Delete all per-group data for a group (manual cleanup)."""
        gid = str(group_id)
        tables = ("group_settings", "members", "rules", "join_requests", "verdicts",
                  "penalties", "appeals", "evidence", "daily_traffic", "templates", "admins")
        counts = {}
        with self._connect() as conn:
            for tbl in tables:
                try:
                    cur = conn.execute(f"DELETE FROM {tbl} WHERE group_id=?", (gid,))
                    counts[tbl] = int(cur.rowcount)
                except Exception:
                    counts[tbl] = 0
            cur = conn.execute("DELETE FROM groups WHERE group_id=?", (gid,))
            counts["groups"] = int(cur.rowcount)
            conn.commit()
        return counts
