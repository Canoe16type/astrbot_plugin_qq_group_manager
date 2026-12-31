"""审核记录 repository：判定、处罚、申诉、证据、模型缓存、审计日志等。"""

from __future__ import annotations
from ..timeutil import now_iso, today_str, iso_from_datetime, now_local

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from ..scope import make_scope, split_scope
from ..moderation import normalize_text
from ..templates import DEFAULT_TEMPLATES, default_content, default_format, validate_template_fields, template_meta

SCHEMA_VERSION = 2


class ModerationRepository:
    """类 ModerationRepository：moderation_repository 模块的数据/业务对象。"""
    def set_verdict_media(self, verdict_id: int, summary: dict) -> bool:
        with self._connect() as conn:
            cur = conn.execute("UPDATE verdicts SET media_json=? WHERE id=?", (json.dumps(summary or {}, ensure_ascii=False)[:2000], int(verdict_id)))
            conn.commit(); return cur.rowcount > 0
    def get_verdict(self, verdict_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT id, ts, group_id, user_id, result, source, matched_json, text_hash, reason, action, admin_note, media_json, content_text, prompt_tokens, completion_tokens, total_tokens, msg_id, reporter, target_name, executed, dry_run, severity, prior_offenses, ban_seconds, skipped_reason, category_code, category_public, confidence, cached_tokens, cache_hit FROM verdicts WHERE id=?", (int(verdict_id),)).fetchone()
        if not row: return None
        d = dict(row)
        try: d["matched"] = json.loads(d.pop("matched_json") or "[]")
        except Exception: d["matched"] = []
        try: d["media"] = json.loads(d.pop("media_json", "{}") or "{}")
        except Exception: d["media"] = {}
        return d
    def trim_verdicts(self, max_records: int) -> int:
        max_records = int(max_records or 0)
        if max_records <= 0: return 0
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM verdicts WHERE id NOT IN (SELECT id FROM verdicts ORDER BY id DESC LIMIT ?)", (max_records,))
            conn.commit(); return cur.rowcount
    def prune_old_verdicts(self, keep_days: int) -> int:
        keep_days = max(1, int(keep_days)); from datetime import timedelta
        cutoff = iso_from_datetime(now_local() - timedelta(days=keep_days))
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM verdicts WHERE ts < ?", (cutoff,)); conn.commit(); return cur.rowcount
    def clear_verdicts(self, group_id: str) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM verdicts WHERE group_id=?", (str(group_id),)); conn.commit(); return cur.rowcount
    def recent_verdicts(self, group_id: str = "", limit: int = 50) -> list[dict]:
        limit = max(1, min(int(limit), 200))
        with self._connect() as conn:
            if group_id:
                rows = conn.execute("SELECT id, ts, group_id, user_id, result, source, matched_json, text_hash, reason, action, msg_id, reporter, executed, dry_run, severity, ban_seconds, skipped_reason, category_code, category_public, confidence, cached_tokens FROM verdicts WHERE group_id = ? ORDER BY id DESC LIMIT ?", (str(group_id), limit)).fetchall()
            else:
                rows = conn.execute("SELECT id, ts, group_id, user_id, result, source, matched_json, text_hash, reason, action, msg_id, reporter, executed, dry_run, severity, ban_seconds, skipped_reason, category_code, category_public, confidence, cached_tokens FROM verdicts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for row in reversed(rows):
            d = dict(row)
            try: d["matched"] = json.loads(d.pop("matched_json") or "[]")
            except Exception: d["matched"] = []
            out.append(d)
        return out
    def audit(self, level: str, module: str, message: str, *, actor: str = "", bot: str = "",
               group: str = "", action: str = "", content: str = "", result: str = "ok") -> None:
        """写入中文结构化审计日志；保留原始 message 兼容旧数据，同时写入展示字段。"""
        import re as _re
        from ..observability import module_label, translate_audit_message, level_label, result_label
        raw = str(message).replace("\r", " ").replace("\n", " ")[:500]
        mod = str(module or "")[:40]
        # 从旧格式消息里尽量提取群/成员尾号；没有上下文时给合理默认值
        grp = str(group or "")
        if not grp:
            m = _re.search(r"\bgroup=([^\s,;]+)", raw)
            if m: grp = m.group(1)
        who = str(actor or "")
        if not who:
            mt = _re.search(r"\btail=([^\s,;]+)", raw)
            if mt: who = "成员尾号 " + mt.group(1)[-6:]
        if not who:
            low_mod = mod.lower()
            if low_mod.startswith("web/") or low_mod in {"auto_approval", "backup", "appeals", "evidence", "verdicts", "todo", "maintenance", "logs", "audit", "rules", "lexicons", "templates"}:
                who = "网页管理员"
            else:
                who = "系统"
        act_cn, content_cn = translate_audit_message(mod, raw)
        if action: act_cn = str(action)[:60]
        if content: content_cn = str(content)[:500]
        clean_level = str(level or "INFO").upper()[:10]
        ml = module_label(mod)
        row = {
            "ts": now_iso(),
            "level": clean_level, "module": mod, "message": raw,
            "module_label": ml, "bot": str(bot or "-")[:60], "group_id": str(grp or "-")[:80],
            "actor": who[:80], "action": act_cn, "content": content_cn,
            "result": result_label(result or "ok"),
        }
        with self._connect() as conn:
            conn.execute("INSERT INTO audit_log(ts, level, module, message, module_label, bot, group_id, actor, action, content, result) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (row["ts"], row["level"], row["module"], row["message"], row["module_label"], row["bot"],
                          row["group_id"], row["actor"], row["action"], row["content"], row["result"]))
            conn.commit()
        hook = getattr(self, "audit_hook", None)
        if callable(hook):
            try:
                hook(clean_level, mod, raw, actor=row["actor"], bot=row["bot"], group=row["group_id"],
                     action=row["action"], content=row["content"], result=row["result"], module_label=ml)
            except TypeError:
                try: hook(clean_level, mod, raw)
                except Exception: pass
            except Exception:
                pass
    def prune_old_audit(self, keep_days: int) -> int:
        from datetime import timedelta as _td
        cutoff = iso_from_datetime(now_local() - _td(days=max(1, int(keep_days))))
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM audit_log WHERE ts < ?", (cutoff,)); conn.commit(); return cur.rowcount
    def _audit_where(self, level: str = "", category: str = "", q: str = "", date: str = "") -> tuple[str, list]:
        sql = " WHERE 1=1"; args: list = []
        if level: sql += " AND level=?"; args.append(str(level))
        if category:
            c = str(category).strip()
            if c.endswith("*") or c.endswith("%"):
                sql += " AND module LIKE ?"; args.append(c.rstrip("*%") + "%")
            else:
                sql += " AND (module=? OR module_label=?)"; args.extend([c, c])
        if q:
            sql += " AND (message LIKE ? OR content LIKE ? OR actor LIKE ? OR action LIKE ? OR module_label LIKE ?)"
            _q = "%" + str(q) + "%"; args.extend([_q, _q, _q, _q, _q])
        if date: sql += " AND substr(ts,1,10)=?"; args.append(str(date))
        return sql, args
    def search_audit(self, level: str = "", category: str = "", q: str = "", limit: int = 100, offset: int = 0, date: str = "") -> list[dict]:
        limit = max(1, min(int(limit), 500)); offset = max(0, int(offset))
        where, args = self._audit_where(level, category, q, date)
        sql = "SELECT id, ts, level, module, module AS category, module_label, message, bot, group_id, actor, action, content, result FROM audit_log" + where + " ORDER BY id DESC LIMIT ? OFFSET ?"
        args.extend([limit, offset])
        with self._connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
    def count_audit(self, level: str = "", category: str = "", q: str = "", date: str = "") -> int:
        where, args = self._audit_where(level, category, q, date)
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) c FROM audit_log" + where, args).fetchone()
        return int(row["c"] or 0) if row else 0
    def recent_audit(self, limit: int = 50) -> list[dict[str, str]]:
        limit = max(1, min(int(limit), 500))
        with self._connect() as conn:
            rows = conn.execute("SELECT id, ts, level, module, module AS category, module_label, message, bot, group_id, actor, action, content, result FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in reversed(rows)]
    def delete_audit(self, audit_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM audit_log WHERE id=?", (int(audit_id),))
            conn.commit(); return cur.rowcount > 0
    def clear_audit(self, level: str = "", category: str = "", q: str = "", date: str = "", all: bool = False) -> int:
        if all:
            where, args = "", []
        else:
            where, args = self._audit_where(level, category, q, date)
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM audit_log" + where, args)
            conn.commit(); return int(cur.rowcount or 0)
    def record_verdict(self, group_id: str, result: str, *, user_id: str = "", source: str = "",
                       matched: list[str] | None = None, text_hash: str = "", reason: str = "",
                       action: str = "", content_text: str = "", prompt_tokens: int = 0,
                       completion_tokens: int = 0, total_tokens: int = 0,
                       msg_id: str = "", reporter: str = "", target_name: str = "",
                       executed: int = 0, dry_run: int = 0, severity: str = "",
                       prior_offenses: int = 0, ban_seconds: int = 0, skipped_reason: str = "",
                       category_code: str = "", category_public: str = "", confidence: float = 0.0,
                       cached_tokens: int = 0, cache_hit: int = 0) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO verdicts(ts, group_id, user_id, result, source, matched_json, text_hash, reason, action, content_text, prompt_tokens, completion_tokens, total_tokens, msg_id, reporter, target_name, executed, dry_run, severity, prior_offenses, ban_seconds, skipped_reason, category_code, category_public, confidence, cached_tokens, cache_hit) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (now_iso(), str(group_id), str(user_id), str(result), str(source),
                 json.dumps(matched or [], ensure_ascii=False), str(text_hash), str(reason), str(action), str(content_text or "")[:1000],
                 int(prompt_tokens or 0), int(completion_tokens or 0), int(total_tokens or 0),
                 str(msg_id or ""), str(reporter or ""), str(target_name or ""), int(executed or 0), int(dry_run or 0),
                 str(severity or ""), int(prior_offenses or 0), int(ban_seconds or 0), str(skipped_reason or "")[:200],
                 str(category_code or ""), str(category_public or "")[:200], float(confidence or 0), int(cached_tokens or 0),
                 int(cache_hit or 0)))
            conn.commit(); return int(cur.lastrowid)
    def model_cache_get(self, key: str) -> dict | None:
        now = int(time.time())
        with self._connect() as conn:
            row = conn.execute("SELECT record_json, expires_at FROM model_cache WHERE cache_key=?", (str(key),)).fetchone()
            if not row:
                return None
            if int(row["expires_at"] or 0) <= now:
                conn.execute("DELETE FROM model_cache WHERE cache_key=?", (str(key),)); conn.commit()
                return None
            conn.execute("UPDATE model_cache SET hits=hits+1, last_hit_at=? WHERE cache_key=?", (now, str(key)))
            conn.commit()
        try:
            return json.loads(row["record_json"] or "{}")
        except Exception:
            return None
    def model_cache_set(self, key: str, record: dict, ttl_seconds: int, max_rows: int = 5000) -> None:
        now = int(time.time()); expires = now + max(60, int(ttl_seconds))
        with self._connect() as conn:
            conn.execute("INSERT OR REPLACE INTO model_cache(cache_key, record_json, created_at, expires_at, hits, last_hit_at) VALUES(?,?,?,?,0,?)",
                         (str(key), json.dumps(record, ensure_ascii=False), now, expires, now))
            conn.execute("DELETE FROM model_cache WHERE expires_at<=?", (now,))
            try:
                max_rows = max(50, int(max_rows))
                cnt = int(conn.execute("SELECT COUNT(*) FROM model_cache").fetchone()[0])
                if cnt > max_rows:
                    conn.execute("DELETE FROM model_cache WHERE cache_key IN (SELECT cache_key FROM model_cache ORDER BY COALESCE(last_hit_at,0) ASC, created_at ASC LIMIT ?)",
                                 (cnt - max_rows,))
            except Exception:
                pass
            conn.commit()
    def model_cache_clear(self) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM model_cache"); conn.commit(); return int(cur.rowcount or 0)
    def model_cache_stats(self) -> dict:
        now = int(time.time())
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) c, COALESCE(SUM(hits),0) h, COALESCE(SUM(CASE WHEN expires_at>? THEN 1 ELSE 0 END),0) active FROM model_cache", (now,)).fetchone()
            expired = conn.execute("SELECT COUNT(*) c FROM model_cache WHERE expires_at<=?", (now,)).fetchone()
        return {"entries": int(row["c"] or 0), "active": int(row["active"] or 0),
                "hits": int(row["h"] or 0), "expired": int(expired["c"] or 0) if expired else 0}
    def list_pending_verdicts(self, group_id: str = "", limit: int = 100) -> list[dict]:
        """Verdicts waiting for human review (manual review / low-confidence todo)."""
        limit = max(1, min(int(limit), 500))
        where = ("executed=0 AND dry_run=0 "
                 "AND action IN ('pending','pending_review') "
                 "AND COALESCE(skipped_reason,'') NOT IN ('unattributed','dry_run','manual_dismiss')")
        args: list = []
        if group_id:
            where += " AND group_id=?"; args.append(str(group_id))
        args.append(limit)
        sql = ("SELECT id, ts, group_id, user_id, reporter, target_name, reason, content_text, "
               "category_code, category_public, severity, confidence, msg_id, action, skipped_reason "
               "FROM verdicts WHERE " + where + " ORDER BY id DESC LIMIT ?")
        with self._connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
    def count_variant_hits(self, group_id: str, user_id: str, days: int = 7) -> int:
        """Count keyword-variant suspicious hits for a member in recent N days."""
        try:
            since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - max(1, int(days)) * 86400))
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT COUNT(*) c FROM verdicts WHERE group_id=? AND user_id=? AND result='violation' "
                    "AND source LIKE 'keyword_variant%' AND ts>=?", (str(group_id), str(user_id), since)).fetchone()
            return int(row["c"] or 0) if row else 0
        except Exception:
            return 0
    def find_verdict_by_msg(self, group_id: str, msg_id: str) -> dict | None:
        if not msg_id:
            return None
        with self._connect() as conn:
            row = conn.execute("SELECT id, ts, result, source, action, executed, dry_run FROM verdicts WHERE group_id=? AND msg_id=? ORDER BY id DESC LIMIT 1",
                               (str(group_id), str(msg_id))).fetchone()
        return dict(row) if row else None
    def update_verdict_fields(self, verdict_id: int, **fields) -> bool:
        allowed = {"action", "executed", "dry_run", "skipped_reason", "reason", "severity", "prior_offenses", "ban_seconds",
                   "category_code", "category_public", "confidence", "cached_tokens"}
        sets = []; vals = []
        for k, v in fields.items():
            if k in allowed:
                sets.append(f"{k}=?"); vals.append(v)
        if not sets:
            return False
        vals.append(int(verdict_id))
        with self._connect() as conn:
            cur = conn.execute(f"UPDATE verdicts SET {', '.join(sets)} WHERE id=?", vals)
            conn.commit(); return cur.rowcount > 0
    def add_penalty(self, group_id: str, user_id: str, action_type: str, target_id: str = "", reason: str = "", verdict_id: int = 0) -> int:
        """写入一条处罚记录（禁言/踢人/撤回等），并保存来源判定与时长。"""
        if action_type not in {"mute", "recall", "kick"}: raise ValueError("invalid action_type")
        with self._connect() as conn:
            cur = conn.execute("INSERT INTO penalties(group_id, user_id, action_type, target_id, reason, verdict_id, created_at) VALUES(?,?,?,?,?,?,?)",
                               (str(group_id), str(user_id), action_type, str(target_id), str(reason)[:300], int(verdict_id), time.time()))
            conn.commit(); return int(cur.lastrowid)
    def list_penalties(self, group_id: str = "", status: str = "") -> list[dict]:
        sql = "SELECT * FROM penalties WHERE 1=1"; args = []
        if group_id: sql += " AND group_id=?"; args.append(str(group_id))
        if status: sql += " AND status=?"; args.append(str(status))
        sql += " ORDER BY id DESC LIMIT 200"
        with self._connect() as conn: rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
    def get_penalty(self, penalty_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM penalties WHERE id=?", (int(penalty_id),)).fetchone()
        return dict(row) if row else None
    def get_penalty_by_verdict(self, group_id: str, verdict_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM penalties WHERE group_id=? AND verdict_id=? ORDER BY id DESC LIMIT 1", (str(group_id), int(verdict_id))).fetchone()
        return dict(row) if row else None
    def list_penalties_by_verdict(self, group_id: str, verdict_id: int) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM penalties WHERE group_id=? AND verdict_id=? ORDER BY id DESC", (str(group_id), int(verdict_id))).fetchall()
        return [dict(r) for r in rows]
    def mark_penalty_revoked(self, penalty_id: int, revoked_by: str = "", reason: str = "") -> bool:
        with self._connect() as conn:
            cur = conn.execute("UPDATE penalties SET status='revoked', revoked_at=?, revoked_by=?, revoke_reason=? WHERE id=? AND status='active'",
                               (time.time(), str(revoked_by)[:80], str(reason)[:300], int(penalty_id)))
            conn.commit(); return cur.rowcount > 0
    def trim_penalties_by_type(self, group_id: str, action_type: str, max_records: int) -> int:
        max_records = int(max_records or 0)
        if max_records <= 0: return 0
        with self._connect() as conn:
            ids = conn.execute("SELECT id FROM penalties WHERE group_id=? AND action_type=? ORDER BY id DESC LIMIT -1 OFFSET ?", (str(group_id), str(action_type), max_records)).fetchall()
            n = 0
            for r in ids:
                cur = conn.execute("DELETE FROM penalties WHERE id=? AND status='active'", (r["id"],)); n += cur.rowcount
            conn.commit(); return n
    def create_appeal(self, group_id: str, user_id: str, reason: str, verdict_id: int = 0) -> int:
        """创建申诉记录，校验是否超过当日申诉次数。"""
        now = time.time()
        with self._connect() as conn:
            cur = conn.execute("INSERT INTO appeals(group_id, user_id, verdict_id, reason, status, created_at, updated_at) VALUES(?,?,?,?,'pending',?,?)",
                               (str(group_id), str(user_id), int(verdict_id or 0), str(reason)[:500], now, now))
            conn.commit(); return int(cur.lastrowid)
    def get_appeal(self, appeal_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM appeals WHERE id=?", (int(appeal_id),)).fetchone()
        return dict(row) if row else None
    def list_appeals(self, group_id: str = "", status: str = "") -> list[dict]:
        sql = "SELECT * FROM appeals WHERE 1=1"; args = []
        if group_id: sql += " AND group_id=?"; args.append(str(group_id))
        if status: sql += " AND status=?"; args.append(str(status))
        sql += " ORDER BY id DESC LIMIT 200"
        with self._connect() as conn: rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
    def resolve_appeal(self, appeal_id: int, result: str, resolved_by: str = "") -> bool:
        """更新申诉处理结果与处理人/处理时间。"""
        if result not in ("accepted", "rejected"): return False
        now = time.time()
        with self._connect() as conn:
            cur = conn.execute("UPDATE appeals SET status='resolved', result=?, resolved_by=?, updated_at=? WHERE id=? AND status='pending'",
                               (str(result), str(resolved_by)[:80], now, int(appeal_id)))
            conn.commit(); return cur.rowcount > 0
    def count_user_appeals_today(self, group_id: str, user_id: str) -> int:
        import datetime as _dt
        start = _dt.datetime.now(_dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM appeals WHERE group_id=? AND user_id=? AND created_at>=?", (str(group_id), str(user_id), start)).fetchone()[0])
    def count_user_violations(self, group_id: str, user_id: str, exclude_verdict_id: int = 0) -> int:
        """有效违规前科次数：排除 dry_run 试跑、已撤销处罚对应的判定及当前判定自身。"""
        with self._connect() as conn:
            return int(conn.execute(
                "SELECT COUNT(*) FROM verdicts v WHERE v.group_id=? AND v.user_id=? AND v.result='violation' "
                "AND COALESCE(v.dry_run,0)=0 AND v.id!=? "
                "AND NOT EXISTS (SELECT 1 FROM penalties p WHERE p.verdict_id=v.id AND p.status='revoked')",
                (str(group_id), str(user_id), int(exclude_verdict_id or 0))).fetchone()[0])
    def add_evidence(self, group_id: str, rel_path: str, mime: str, size: int, verdict_id: int = 0) -> int:
        """登记举报证据图片，并与判定记录关联。"""
        with self._connect() as conn:
            cur = conn.execute("INSERT INTO evidence(group_id, verdict_id, rel_path, mime, size, created_at) VALUES(?,?,?,?,?,?)",
                               (str(group_id), int(verdict_id or 0), str(rel_path), str(mime), int(size), time.time()))
            conn.commit(); return int(cur.lastrowid)
    def get_evidence_id(self, group_id: str, rel_path: str) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT id FROM evidence WHERE group_id=? AND rel_path=? ORDER BY id DESC LIMIT 1", (str(group_id), str(rel_path))).fetchone()
        return int(row["id"]) if row else 0
    def link_evidence_verdict(self, group_id: str, rel_paths: list[str], verdict_id: int) -> int:
        if not rel_paths or not verdict_id: return 0
        with self._connect() as conn:
            n = 0
            for rel in rel_paths:
                cur = conn.execute("UPDATE evidence SET verdict_id=? WHERE group_id=? AND rel_path=? AND verdict_id=0", (int(verdict_id), str(group_id), str(rel)))
                n += cur.rowcount
            conn.commit(); return n
    def list_evidence(self, group_id: str = "", verdict_id: int = 0, limit: int = 50) -> list[dict]:
        limit = max(1, min(int(limit), 200)); args = []; sql = "SELECT id, group_id, verdict_id, rel_path, mime, size, created_at FROM evidence WHERE 1=1"
        if group_id: sql += " AND group_id=?"; args.append(str(group_id))
        if verdict_id: sql += " AND verdict_id=?"; args.append(int(verdict_id))
        sql += " ORDER BY created_at DESC LIMIT ?"; args.append(limit)
        with self._connect() as conn: rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
    def evidence_stats(self) -> dict:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) c, COALESCE(SUM(size),0) b FROM evidence").fetchone()
        c = int(row["c"] or 0); b = int(row["b"] or 0)
        return {"files": c, "count": c, "total_bytes": b, "bytes": b}
    def list_legacy_records(self, source: str = "", limit: int = 100, offset: int = 0) -> list[dict]:
        limit = max(1, min(int(limit), 500)); offset = max(0, int(offset))
        with self._connect() as conn:
            if source:
                rows = conn.execute("SELECT source, record_key, json_value FROM legacy_records WHERE source=? ORDER BY source, record_key LIMIT ? OFFSET ?", (str(source), limit, offset)).fetchall()
            else:
                rows = conn.execute("SELECT source, record_key, json_value FROM legacy_records ORDER BY source, record_key LIMIT ? OFFSET ?", (limit, offset)).fetchall()
        out = []
        for r in rows:
            try: val = json.loads(r["json_value"])
            except Exception: val = r["json_value"]
            out.append({"source": r["source"], "key": r["record_key"], "value": val})
        return out
    def count_legacy_records(self, source: str = "") -> int:
        with self._connect() as conn:
            if source: return int(conn.execute("SELECT COUNT(*) FROM legacy_records WHERE source=?", (str(source),)).fetchone()[0])
            return int(conn.execute("SELECT COUNT(*) FROM legacy_records").fetchone()[0])
    def count_verdicts_today(self, group_id: str = "") -> dict:
        import datetime as _dt
        day = today_str()
        with self._connect() as conn:
            if group_id:
                rows = conn.execute("SELECT result, COUNT(*) c FROM verdicts WHERE group_id=? AND substr(ts,1,10)=? GROUP BY result", (str(group_id), day)).fetchall()
            else:
                rows = conn.execute("SELECT result, COUNT(*) c FROM verdicts WHERE substr(ts,1,10)=? GROUP BY result", (day,)).fetchall()
        out = {"total": 0, "violation": 0, "normal": 0}
        for r in rows:
            c = int(r["c"] or 0); out["total"] += c
            if r["result"] == "violation": out["violation"] += c
            elif r["result"] == "normal": out["normal"] += c
        return out
