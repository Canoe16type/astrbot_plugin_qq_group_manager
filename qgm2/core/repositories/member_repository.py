"""成员档案 repository：昵称/群名片/头像、进退群统计与成员字段更新。"""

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


class MemberRepository:
    """类 MemberRepository：member_repository 模块的数据/业务对象。"""
    def get_member(self, group_id: str, openid: str) -> dict | None:
        """按 group_id + openid 查询单个成员档案。"""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM members WHERE group_id=? AND openid=?", (str(group_id), str(openid))).fetchone()
        return dict(row) if row else None
    def upsert_member_seen(self, group_id: str, openid: str, username: str = "", group_nickname: str = "", avatar: str = "") -> None:
        """记录成员活动：新成员插入，旧成员更新昵称/头像；从离群状态回来时累计入群次数。"""
        now = time.time(); uname = str(username or "").strip()[:80]; gnick = str(group_nickname or "").strip()[:80]; av = str(avatar or "").strip()[:500]
        with self._connect() as conn:
            cur = conn.execute("SELECT status FROM members WHERE group_id=? AND openid=?", (str(group_id), str(openid))).fetchone()
            if cur is None:
                conn.execute("INSERT INTO members(group_id, openid, username, group_nickname, avatar, status, first_seen, last_seen, join_count) VALUES(?,?,?,?,?,'active',?,?,1)",
                             (str(group_id), str(openid), uname, gnick, av, now, now))
            else:
                add_join = 1 if cur["status"] == "left" else 0
                conn.execute("UPDATE members SET username=CASE WHEN ?<>'' THEN ? ELSE username END, group_nickname=CASE WHEN ?<>'' THEN ? ELSE group_nickname END, avatar=CASE WHEN ?<>'' THEN ? ELSE avatar END, status='active', last_seen=?, join_count=join_count+? WHERE group_id=? AND openid=?",
                             (uname, uname, gnick, gnick, av, av, now, add_join, str(group_id), str(openid)))
            conn.commit()
    def update_member_profile(self, group_id: str, openid: str, username: str = "", group_nickname: str = "",
                              avatar: str = "", role: str = "") -> None:
        """从群消息 GroupUser 更新昵称/头像/群身份（owner/admin/member），不改入群统计。"""
        gid = str(group_id); uid = str(openid)
        if not gid or not uid:
            return
        now = time.time(); uname = str(username or "").strip()[:80]; gnick = str(group_nickname or "").strip()[:80]
        av = str(avatar or "").strip()[:500]
        role_norm = str(role or "").strip().lower()
        role_norm = {"owner": "owner", "群主": "owner", "admin": "admin", "administrator": "admin",
                     "管理员": "admin", "群管理员": "admin", "member": "member", "普通成员": "member"}.get(role_norm, "")
        if not (uname or gnick or av or role_norm):
            return
        with self._connect() as conn:
            row = conn.execute("SELECT status FROM members WHERE group_id=? AND openid=?", (gid, uid)).fetchone()
            if row is None:
                conn.execute("INSERT INTO members(group_id, openid, username, group_nickname, avatar, role, status, first_seen, last_seen, join_count) VALUES(?,?,?,?,?,?,'active',?,?,1)",
                             (gid, uid, uname, gnick, av, role_norm or "member", now, now))
            else:
                conn.execute("UPDATE members SET username=CASE WHEN ?<>'' THEN ? ELSE username END, "
                             "group_nickname=CASE WHEN ?<>'' THEN ? ELSE group_nickname END, "
                             "avatar=CASE WHEN ?<>'' THEN ? ELSE avatar END, "
                             "role=CASE WHEN ?<>'' THEN ? ELSE role END, last_seen=? WHERE group_id=? AND openid=?",
                             (uname, uname, gnick, gnick, av, av, role_norm, role_norm, now, gid, uid))
            conn.commit()
    def mark_member_left(self, group_id: str, openid: str) -> bool:
        """把成员标记为已退群并累计退群次数。"""
        with self._connect() as conn:
            cur = conn.execute("UPDATE members SET status='left', leave_count=leave_count+1, left_at=? WHERE group_id=? AND openid=? AND status='active'",
                               (time.time(), str(group_id), str(openid)))
            conn.commit(); return cur.rowcount > 0
    def update_member_username(self, group_id: str, openid: str, username: str) -> bool:
        if not str(username or "").strip(): return False
        with self._connect() as conn:
            cur = conn.execute("UPDATE members SET username=?, last_seen=? WHERE group_id=? AND openid=?",
                               (str(username)[:80], time.time(), str(group_id), str(openid)))
            conn.commit(); return cur.rowcount > 0
    def update_member_fields(self, group_id: str, openid: str, **fields) -> bool:
        gid = str(group_id); uid = str(openid)
        if fields.get("status") == "left":
            changed = self.mark_member_left(gid, uid)
        else:
            changed = True
        allowed = {"note": 300, "username": 80, "group_nickname": 80, "role": 30, "avatar": 500}
        updates = {}; args = []
        for k, size in allowed.items():
            if k in fields and fields[k] is not None:
                updates[k] = str(fields[k])[:size]
        if fields.get("status") == "active":
            updates["status"] = "active"
        if not updates: return changed
        sql = "UPDATE members SET " + ", ".join(f"{k}=?" for k in updates) + " WHERE group_id=? AND openid=?"
        args = list(updates.values()) + [gid, uid]
        with self._connect() as conn:
            cur = conn.execute(sql, args); conn.commit()
            return bool(cur.rowcount > 0 or changed)
    def list_members(self, group_id: str, query: str = "", status: str = "", limit: int = 50, offset: int = 0) -> list[dict]:
        """分页/搜索成员列表，供 Web 成员档案页使用。"""
        limit = max(1, min(int(limit), 200)); offset = max(0, int(offset))
        sql = "SELECT * FROM members WHERE group_id=?"; args = [str(group_id)]
        if status: sql += " AND status=?"; args.append(str(status))
        if query:
            sql += " AND (username LIKE ? OR group_nickname LIKE ? OR openid LIKE ? OR note LIKE ?)"
            like = "%" + str(query) + "%"; args.extend([like, like, like, like])
        sql += " ORDER BY last_seen DESC LIMIT ? OFFSET ?"; args.extend([limit, offset])
        with self._connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
    def member_stats(self, group_id: str) -> dict:
        """统计在群/退群/新增成员数量。"""
        with self._connect() as conn:
            active = int(conn.execute("SELECT COUNT(*) FROM members WHERE group_id=? AND status='active'", (str(group_id),)).fetchone()[0])
            left = int(conn.execute("SELECT COUNT(*) FROM members WHERE group_id=? AND status='left'", (str(group_id),)).fetchone()[0])
        return {"active": active, "left": left, "total": active + left}
    def clear_left_members(self, group_id: str) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM members WHERE group_id=? AND status='left'", (str(group_id),)); conn.commit(); return cur.rowcount
    def delete_member(self, group_id: str, openid: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM members WHERE group_id=? AND openid=?", (str(group_id), str(openid)))
            conn.commit(); return cur.rowcount > 0
