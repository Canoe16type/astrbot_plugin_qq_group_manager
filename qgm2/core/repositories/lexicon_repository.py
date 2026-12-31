"""词库与规则 repository：内置词条同步、词库 CRUD、规则表读写。"""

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


class LexiconRepository:
    """类 LexiconRepository：lexicon_repository 模块的数据/业务对象。"""
    def _bump_lexicon_rev(self, conn) -> None:
        row = conn.execute("SELECT value FROM meta WHERE key='lexicon_rev'").fetchone()
        try:
            rev = int(row["value"]) if row else 0
        except Exception:
            rev = 0
        conn.execute("INSERT INTO meta(key, value) VALUES('lexicon_rev', ?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(rev + 1),))
    def _migrate_lexicons_to_tables(self, conn) -> int:
        """Convert legacy JSON-embedded lexicons (data_json.words/patterns) to SQL rows."""
        rows = conn.execute("SELECT id, data_json FROM lexicons").fetchall()
        converted = 0
        for r in rows:
            lid = int(r["id"])
            try:
                data = json.loads(r["data_json"] or "{}")
            except Exception:
                data = {}
            if isinstance(data, list):
                data = {"words": data}
            if not isinstance(data, dict):
                continue
            words = data.get("words") if isinstance(data.get("words"), list) else []
            patterns = data.get("patterns") if isinstance(data.get("patterns"), list) else []
            count = conn.execute("SELECT COUNT(*) c FROM lexicon_entries WHERE lexicon_id=?", (lid,)).fetchone()["c"]
            if count == 0 and (words or patterns):
                for w in words:
                    w = str(w or "").strip()
                    if w:
                        conn.execute("INSERT OR IGNORE INTO lexicon_entries(lexicon_id, entry_type, value, value_norm) VALUES(?,?,?,?)",
                                     (lid, "word", w[:100], normalize_text(w)[:200]))
                for pat in patterns:
                    pat = str(pat or "").strip()
                    if pat:
                        conn.execute("INSERT OR IGNORE INTO lexicon_entries(lexicon_id, entry_type, value, value_norm) VALUES(?,?,?,?)",
                                     (lid, "regex", pat[:200], pat[:200]))
                converted += 1
            if words or patterns:
                meta = {k: v for k, v in data.items() if k not in ("words", "patterns")}
                conn.execute("UPDATE lexicons SET data_json=? WHERE id=?", (json.dumps(meta, ensure_ascii=False), lid))
        if converted:
            self._bump_lexicon_rev(conn)
        return converted
    def lexicon_rev(self) -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key='lexicon_rev'").fetchone()
            return str(row["value"]) if row else "0"
    def _lexicon_entries(self, conn, lexicon_id: int) -> tuple[list[str], list[str]]:
        rows = conn.execute("SELECT entry_type, value FROM lexicon_entries WHERE lexicon_id=? ORDER BY id", (lexicon_id,)).fetchall()
        words = [r["value"] for r in rows if r["entry_type"] == "word"]
        patterns = [r["value"] for r in rows if r["entry_type"] == "regex"]
        return words, patterns
    def upsert_lexicon(self, name: str, data: dict, kind: str = "keywords", enabled: bool = True):
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        data = data or {}
        words = []
        seen_w = set()
        for w in (data.get("words") or []):
            s = str(w or "").strip()[:100]
            if s and s not in seen_w:
                seen_w.add(s); words.append(s)
        patterns = []
        seen_p = set()
        for pat in (data.get("patterns") or []):
            s = str(pat or "").strip()[:200]
            if s and s not in seen_p:
                seen_p.add(s); patterns.append(s)
        metadata = {k: v for k, v in data.items() if k not in ("words", "patterns")}
        with self._connect() as conn:
            conn.execute("INSERT INTO lexicons(name, kind, enabled, data_json, updated_at) VALUES(?,?,?,?,?) "
                         "ON CONFLICT(name) DO UPDATE SET kind=excluded.kind, enabled=excluded.enabled, data_json=excluded.data_json, updated_at=excluded.updated_at",
                         (str(name)[:100], str(kind), 1 if enabled else 0, json.dumps(metadata, ensure_ascii=False)[:20000], now))
            lid = int(conn.execute("SELECT id FROM lexicons WHERE name=?", (str(name)[:100],)).fetchone()["id"])
            conn.execute("DELETE FROM lexicon_entries WHERE lexicon_id=?", (lid,))
            if words:
                conn.executemany("INSERT OR IGNORE INTO lexicon_entries(lexicon_id, entry_type, value, value_norm) VALUES(?,?,?,?)",
                                 [(lid, "word", w, normalize_text(w)[:200]) for w in words])
            if patterns:
                conn.executemany("INSERT OR IGNORE INTO lexicon_entries(lexicon_id, entry_type, value, value_norm) VALUES(?,?,?,?)",
                                 [(lid, "regex", pat, pat[:200]) for pat in patterns])
            self._bump_lexicon_rev(conn)
            conn.commit()
        full = dict(metadata); full["words"] = words; full["patterns"] = patterns
        return {"name": str(name), "kind": str(kind), "enabled": bool(enabled), "data": full,
                "updated_at": now, "word_count": len(words), "pattern_count": len(patterns)}
    def list_lexicons(self, include_entries: bool = True) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT l.id, l.name, l.kind, l.enabled, l.data_json, l.updated_at, "
                "(SELECT COUNT(*) FROM lexicon_entries e WHERE e.lexicon_id=l.id AND e.entry_type='word') word_count, "
                "(SELECT COUNT(*) FROM lexicon_entries e WHERE e.lexicon_id=l.id AND e.entry_type='regex') pattern_count "
                "FROM lexicons l ORDER BY l.name").fetchall()
            entries: dict[int, tuple[list[str], list[str]]] = {}
            if include_entries:
                for er in conn.execute("SELECT lexicon_id, entry_type, value FROM lexicon_entries ORDER BY id").fetchall():
                    lid = int(er["lexicon_id"])
                    w, p = entries.setdefault(lid, ([], []))
                    (w if er["entry_type"] == "word" else p).append(er["value"])
        out = []
        for r in rows:
            try:
                data = json.loads(r["data_json"] or "{}")
            except Exception:
                data = {}
            if include_entries:
                words, patterns = entries.get(int(r["id"]), ([], []))
                data["words"] = words; data["patterns"] = patterns
            out.append({"id": r["id"], "name": r["name"], "kind": r["kind"], "enabled": bool(r["enabled"]),
                        "data": data, "updated_at": r["updated_at"],
                        "word_count": int(r["word_count"] or 0), "pattern_count": int(r["pattern_count"] or 0)})
        return out
    def delete_lexicon(self, name: str) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT id FROM lexicons WHERE name=?", (str(name),)).fetchone()
            if not row:
                return False
            lid = int(row["id"])
            conn.execute("DELETE FROM lexicon_entries WHERE lexicon_id=?", (lid,))
            cur = conn.execute("DELETE FROM lexicons WHERE id=?", (lid,))
            self._bump_lexicon_rev(conn)
            conn.commit(); return cur.rowcount > 0
    def lexicon_entries_for_names(self, enabled_names: list[str] | None = None) -> tuple[list[str], list[str]]:
        """Return (words, patterns) for globally enabled lexicons (optionally restricted to names)."""
        with self._connect() as conn:
            params: list[Any] = []
            where = "l.enabled=1"
            if enabled_names:
                names = [str(x) for x in enabled_names][:500]
                where += " AND l.name IN (" + ",".join("?" for _ in names) + ")"
                params.extend(names)
            rows = conn.execute(
                "SELECT e.entry_type, e.value FROM lexicon_entries e JOIN lexicons l ON l.id=e.lexicon_id "
                f"WHERE {where} ORDER BY e.id", params).fetchall()
        words = [r["value"] for r in rows if r["entry_type"] == "word"]
        patterns = [r["value"] for r in rows if r["entry_type"] == "regex"]
        return words, patterns
    def add_rule(self, group_id: str, content: str, severity: str = "normal", mute_minutes: int = 0) -> int:
        sev = severity if severity in ("low", "normal", "high") else "normal"
        with self._connect() as conn:
            cur = conn.execute("INSERT INTO rules(group_id, content, severity, mute_minutes, enabled, updated_at) VALUES(?,?,?,?,1,?)",
                               (str(group_id), str(content or "").strip()[:1000], sev, max(0, min(int(mute_minutes or 0), 43200)), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
            conn.commit(); return int(cur.lastrowid)
    def list_rules(self, group_id: str, enabled_only: bool = True) -> list[dict]:
        sql = "SELECT * FROM rules WHERE group_id=?" + (" AND enabled=1" if enabled_only else "") + " ORDER BY id"
        with self._connect() as conn:
            rows = conn.execute(sql, (str(group_id),)).fetchall()
        return [dict(r) for r in rows]
    def update_rule(self, group_id: str, rule_id: int, **fields) -> bool:
        allowed = {"content", "severity", "mute_minutes", "enabled"}; updates = {}
        for k, v in fields.items():
            if k not in allowed or v is None: continue
            if k == "content": updates[k] = str(v).strip()[:1000]
            elif k == "severity": updates[k] = v if v in {"low", "normal", "high"} else "normal"
            elif k == "mute_minutes": updates[k] = max(0, min(int(v), 43200))
            elif k == "enabled": updates[k] = int(bool(v))
        if not updates: return False
        sql = "UPDATE rules SET " + ", ".join(f"{k}=?" for k in updates) + ", updated_at=? WHERE group_id=? AND id=?"
        args = list(updates.values()) + [time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), str(group_id), int(rule_id)]
        with self._connect() as conn:
            cur = conn.execute(sql, args); conn.commit(); return cur.rowcount > 0
    def delete_rule(self, group_id: str, rule_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM rules WHERE group_id=? AND id=?", (str(group_id), int(rule_id))); conn.commit(); return cur.rowcount > 0
    def clear_rules(self, group_id: str) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM rules WHERE group_id=?", (str(group_id),)); conn.commit(); return cur.rowcount
    def get_lexicon(self, name: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM lexicons WHERE name=?", (str(name),)).fetchone()
            if not row:
                return None
            words, patterns = self._lexicon_entries(conn, int(row["id"]))
        d = dict(row)
        try:
            data = json.loads(d.pop("data_json") or "{}")
        except Exception:
            data = {}
        data["words"] = words; data["patterns"] = patterns
        d["data"] = data
        d["word_count"] = len(words); d["pattern_count"] = len(patterns)
        return d
    def set_lexicon_enabled(self, name: str, enabled: bool) -> bool:
        with self._connect() as conn:
            cur = conn.execute("UPDATE lexicons SET enabled=?, updated_at=? WHERE name=?",
                               (1 if enabled else 0, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), str(name)))
            if cur.rowcount > 0:
                self._bump_lexicon_rev(conn)
            conn.commit(); return cur.rowcount > 0
    def rename_lexicon(self, old: str, new: str) -> bool:
        old, new = str(old or "").strip(), str(new or "").strip()
        if not old or not new: return False
        with self._connect() as conn:
            exists = conn.execute("SELECT 1 FROM lexicons WHERE name=?", (new,)).fetchone()
            if exists and new != old: return False
            cur = conn.execute("UPDATE lexicons SET name=?, updated_at=? WHERE name=?",
                               (new[:60], time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), old))
            if cur.rowcount > 0:
                self._bump_lexicon_rev(conn)
            conn.commit(); return cur.rowcount > 0
