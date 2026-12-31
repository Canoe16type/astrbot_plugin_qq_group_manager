"""存储基础设施 repository。

负责数据库连接、PRAGMA、schema 初始化/兼容迁移、KV 与全局/群设置读写、
以及 quick_check / repair 等基础能力。业务表的 SQL 请放到对应领域 repository。"""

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


class StorageUnavailable(RuntimeError):
    """Raised when Python has no usable sqlite3 module."""


class BaseRepository:
    """类 BaseRepository：base_repository 模块的数据/业务对象。"""
    def __init__(self, db_path: Path):
        """保存数据库路径并确保父目录存在。"""
        self.db_path = Path(db_path)
        if sqlite3 is None:
            raise StorageUnavailable("Python sqlite3 module is unavailable")
    def _connect(self) -> sqlite3.Connection:
        """建立 SQLite 连接，开启 WAL、外键与忙等待超时。"""
        conn = sqlite3.connect(str(self.db_path), timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 3000")
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute("PRAGMA temp_store = MEMORY")
            conn.execute("PRAGMA cache_size = -4096")
        except sqlite3.DatabaseError:
            pass
        return conn
    def init(self) -> None:
        """初始化所有表/索引，并执行原子化的列补全等兼容迁移。"""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS group_settings (
                    group_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
                    PRIMARY KEY (group_id, key)
                );
                CREATE TABLE IF NOT EXISTS groups (
                    group_id TEXT PRIMARY KEY, alias TEXT NOT NULL DEFAULT '',
                    enabled INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL DEFAULT '',
                    platform_id TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS daily_traffic (
                    group_id TEXT NOT NULL, day TEXT NOT NULL, messages INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (group_id, day)
                );
                CREATE TABLE IF NOT EXISTS join_requests (
                    group_id TEXT NOT NULL, member_openid TEXT NOT NULL, username TEXT NOT NULL DEFAULT '',
                    verify_info TEXT NOT NULL DEFAULT '', risk_tips TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending', raw_json TEXT NOT NULL DEFAULT '',
                    notified INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL, PRIMARY KEY (group_id, member_openid)
                );
                CREATE TABLE IF NOT EXISTS admins (
                    group_id TEXT NOT NULL, user_id TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'admin',
                    PRIMARY KEY (group_id, user_id)
                );
                CREATE TABLE IF NOT EXISTS templates (
                    scope TEXT NOT NULL, group_id TEXT NOT NULL DEFAULT '', key TEXT NOT NULL,
                    type TEXT NOT NULL, content TEXT NOT NULL, image_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL, PRIMARY KEY (scope, group_id, key)
                );
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, level TEXT NOT NULL,
                    module TEXT NOT NULL, message TEXT NOT NULL,
                    module_label TEXT NOT NULL DEFAULT '', bot TEXT NOT NULL DEFAULT '',
                    group_id TEXT NOT NULL DEFAULT '', actor TEXT NOT NULL DEFAULT '',
                    action TEXT NOT NULL DEFAULT '', content TEXT NOT NULL DEFAULT '',
                    result TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts);
                CREATE TABLE IF NOT EXISTS members (
                    group_id TEXT NOT NULL, openid TEXT NOT NULL,
                    username TEXT NOT NULL DEFAULT '', group_nickname TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '', role TEXT NOT NULL DEFAULT '',
                    msg_count INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active',
                    first_seen REAL NOT NULL DEFAULT 0, last_seen REAL NOT NULL DEFAULT 0,
                    left_at REAL NOT NULL DEFAULT 0, join_count INTEGER NOT NULL DEFAULT 0,
                    leave_count INTEGER NOT NULL DEFAULT 0,
                    avatar TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (group_id, openid)
                );
                CREATE INDEX IF NOT EXISTS idx_members_group ON members(group_id, status);
                CREATE TABLE IF NOT EXISTS legacy_records (
                    source TEXT NOT NULL, record_key TEXT NOT NULL, json_value TEXT NOT NULL,
                    PRIMARY KEY (source, record_key)
                );
                CREATE TABLE IF NOT EXISTS rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, group_id TEXT NOT NULL,
                    content TEXT NOT NULL, severity TEXT NOT NULL DEFAULT 'normal',
                    mute_minutes INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_rules_group ON rules(group_id, enabled);
                CREATE TABLE IF NOT EXISTS lexicons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
                    kind TEXT NOT NULL DEFAULT 'keywords', enabled INTEGER NOT NULL DEFAULT 1,
                    data_json TEXT NOT NULL DEFAULT '{}', updated_at TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS model_cache (
                    cache_key TEXT PRIMARY KEY,
                    record_json TEXT NOT NULL,
                    created_at INTEGER NOT NULL DEFAULT 0,
                    expires_at INTEGER NOT NULL DEFAULT 0,
                    hits INTEGER NOT NULL DEFAULT 0,
                    last_hit_at INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_model_cache_exp ON model_cache(expires_at);
                CREATE TABLE IF NOT EXISTS lexicon_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    lexicon_id INTEGER NOT NULL,
                    entry_type TEXT NOT NULL DEFAULT 'word',
                    value TEXT NOT NULL,
                    value_norm TEXT NOT NULL DEFAULT '',
                    UNIQUE(lexicon_id, entry_type, value)
                );
                CREATE INDEX IF NOT EXISTS idx_lexicon_entries_lex ON lexicon_entries(lexicon_id);
                CREATE INDEX IF NOT EXISTS idx_lexicon_entries_type ON lexicon_entries(entry_type);
                CREATE TABLE IF NOT EXISTS penalties (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, group_id TEXT NOT NULL, user_id TEXT NOT NULL,
                    action_type TEXT NOT NULL, target_id TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active', reason TEXT NOT NULL DEFAULT '',
                    verdict_id INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL,
                    revoked_at REAL NOT NULL DEFAULT 0, revoked_by TEXT NOT NULL DEFAULT '',
                    revoke_reason TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_penalties_group ON penalties(group_id, status);
                CREATE TABLE IF NOT EXISTS appeals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, group_id TEXT NOT NULL,
                    user_id TEXT NOT NULL, verdict_id INTEGER NOT NULL DEFAULT 0,
                    reason TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending',
                    result TEXT NOT NULL DEFAULT '', resolved_by TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL, updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_appeals_group ON appeals(group_id, status);
                CREATE TABLE IF NOT EXISTS evidence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, group_id TEXT NOT NULL,
                    verdict_id INTEGER NOT NULL DEFAULT 0, rel_path TEXT NOT NULL UNIQUE,
                    mime TEXT NOT NULL, size INTEGER NOT NULL, created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_evidence_group ON evidence(group_id, created_at);
                CREATE TABLE IF NOT EXISTS recent_messages (
                    group_id TEXT NOT NULL, msg_id TEXT NOT NULL DEFAULT '',
                    sender TEXT NOT NULL DEFAULT '', sender_name TEXT NOT NULL DEFAULT '',
                    text TEXT NOT NULL DEFAULT '', images_json TEXT NOT NULL DEFAULT '[]',
                    files_json TEXT NOT NULL DEFAULT '[]', voices_json TEXT NOT NULL DEFAULT '[]',
                    file_names_json TEXT NOT NULL DEFAULT '{}', ts REAL NOT NULL DEFAULT 0,
                    PRIMARY KEY(group_id, msg_id)
                );
                CREATE INDEX IF NOT EXISTS idx_recent_group_ts ON recent_messages(group_id, ts);
                CREATE TABLE IF NOT EXISTS verdicts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL,
                    group_id TEXT NOT NULL, user_id TEXT NOT NULL DEFAULT '', result TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT '', matched_json TEXT NOT NULL DEFAULT '[]',
                    text_hash TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '',
                    action TEXT NOT NULL DEFAULT '', admin_note TEXT NOT NULL DEFAULT '',
                    media_json TEXT NOT NULL DEFAULT '{}', content_text TEXT NOT NULL DEFAULT '',
                    prompt_tokens INTEGER NOT NULL DEFAULT 0, completion_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    cache_hit INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_verdicts_group_ts ON verdicts(group_id, ts);
                """
            )
            # 入群申请通知状态：0=未通知/待重试，1=已发送；兼容旧库补列
            try:
                _jr_cols = {r[1] for r in conn.execute("PRAGMA table_info(join_requests)").fetchall()}
                if "notified" not in _jr_cols:
                    conn.execute("ALTER TABLE join_requests ADD COLUMN notified INTEGER NOT NULL DEFAULT 0")
            except Exception:
                pass
            acols = {r[1] for r in conn.execute("PRAGMA table_info(audit_log)").fetchall()}
            for _acol, _add in (
                ("module_label", "TEXT NOT NULL DEFAULT ''"), ("bot", "TEXT NOT NULL DEFAULT ''"),
                ("group_id", "TEXT NOT NULL DEFAULT ''"), ("actor", "TEXT NOT NULL DEFAULT ''"),
                ("action", "TEXT NOT NULL DEFAULT ''"), ("content", "TEXT NOT NULL DEFAULT ''"),
                ("result", "TEXT NOT NULL DEFAULT ''"),
            ):
                if _acol not in acols:
                    conn.execute(f"ALTER TABLE audit_log ADD COLUMN {_acol} {_add}")
            # 时区迁移：旧记录是 UTC ...Z，统一改为 AstrBot 配置时区的本地偏移时间，避免页面显示 8 小时前
            try:
                from datetime import datetime as _dt, timezone as _tz
                from ..timeutil import now_local as _now_local
                _tzinfo = _now_local().tzinfo
                for _tbl in ("audit_log", "verdicts"):
                    try:
                        _rows = conn.execute(f"SELECT id, ts FROM {_tbl} WHERE ts LIKE '%Z'").fetchall()
                        for _id, _ts in _rows:
                            try:
                                _d = _dt.strptime(str(_ts), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_tz.utc).astimezone(_tzinfo)
                                conn.execute(f"UPDATE {_tbl} SET ts=? WHERE id=?", (_d.strftime("%Y-%m-%dT%H:%M:%S%z"), _id))
                            except Exception:
                                continue
                    except Exception:
                        continue
            except Exception:
                pass
            cols = {r[1] for r in conn.execute("PRAGMA table_info(groups)").fetchall()}
            if "platform_id" not in cols:
                conn.execute("ALTER TABLE groups ADD COLUMN platform_id TEXT NOT NULL DEFAULT ''")
            if "remote_name" not in cols:
                conn.execute("ALTER TABLE groups ADD COLUMN remote_name TEXT NOT NULL DEFAULT ''")
            if "raw_group_id" not in cols:
                conn.execute("ALTER TABLE groups ADD COLUMN raw_group_id TEXT NOT NULL DEFAULT ''")
            if "owner_openid" not in cols:
                conn.execute("ALTER TABLE groups ADD COLUMN owner_openid TEXT NOT NULL DEFAULT ''")
            vcols = {r[1] for r in conn.execute("PRAGMA table_info(verdicts)").fetchall()}
            if "media_json" not in vcols:
                conn.execute("ALTER TABLE verdicts ADD COLUMN media_json TEXT NOT NULL DEFAULT '{}'")
            if "content_text" not in vcols:
                conn.execute("ALTER TABLE verdicts ADD COLUMN content_text TEXT NOT NULL DEFAULT ''")
            if "prompt_tokens" not in vcols:
                conn.execute("ALTER TABLE verdicts ADD COLUMN prompt_tokens INTEGER NOT NULL DEFAULT 0")
            if "completion_tokens" not in vcols:
                conn.execute("ALTER TABLE verdicts ADD COLUMN completion_tokens INTEGER NOT NULL DEFAULT 0")
            if "total_tokens" not in vcols:
                conn.execute("ALTER TABLE verdicts ADD COLUMN total_tokens INTEGER NOT NULL DEFAULT 0")
            if "cache_hit" not in vcols:
                conn.execute("ALTER TABLE verdicts ADD COLUMN cache_hit INTEGER NOT NULL DEFAULT 0")
            for col, ddl in (
                ("msg_id", "TEXT NOT NULL DEFAULT ''"), ("reporter", "TEXT NOT NULL DEFAULT ''"),
                ("target_name", "TEXT NOT NULL DEFAULT ''"), ("executed", "INTEGER NOT NULL DEFAULT 0"),
                ("dry_run", "INTEGER NOT NULL DEFAULT 0"), ("severity", "TEXT NOT NULL DEFAULT ''"),
                ("prior_offenses", "INTEGER NOT NULL DEFAULT 0"), ("ban_seconds", "INTEGER NOT NULL DEFAULT 0"),
                ("skipped_reason", "TEXT NOT NULL DEFAULT ''"),
                ("category_code", "TEXT NOT NULL DEFAULT ''"), ("category_public", "TEXT NOT NULL DEFAULT ''"),
                ("confidence", "REAL NOT NULL DEFAULT 0"), ("cached_tokens", "INTEGER NOT NULL DEFAULT 0"),
            ):
                if col not in vcols:
                    conn.execute(f"ALTER TABLE verdicts ADD COLUMN {col} {ddl}")
            mcols = {r[1] for r in conn.execute("PRAGMA table_info(members)").fetchall()}
            if "join_count" not in mcols:
                conn.execute("ALTER TABLE members ADD COLUMN join_count INTEGER NOT NULL DEFAULT 0")
            if "leave_count" not in mcols:
                conn.execute("ALTER TABLE members ADD COLUMN leave_count INTEGER NOT NULL DEFAULT 0")
            if "avatar" not in mcols:
                conn.execute("ALTER TABLE members ADD COLUMN avatar TEXT NOT NULL DEFAULT ''")
            conn.execute(
                "INSERT INTO meta(key, value) VALUES('schema_version', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(SCHEMA_VERSION),),
            )
            self._lexicon_migrated = self._migrate_lexicons_to_tables(conn)
            self._canonicalize_legacy_groups(conn)
            conn.execute("INSERT OR IGNORE INTO meta(key, value) VALUES('lexicon_rev', '1')")
            conn.commit()
    def _canonicalize_legacy_groups(self, conn) -> int:
        """Merge legacy raw group_id rows (e.g. '649B...') into canonical 'bot::group' rows."""
        rows = conn.execute("SELECT * FROM groups").fetchall()
        changed = 0
        tables = [r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                  if r["name"] not in {"groups", "sqlite_sequence", "meta", "settings"}]
        for row in rows:
            gid = str(row["group_id"] or "")
            if not gid or "::" in gid:
                continue
            pid = str(row["platform_id"] or "").strip()
            if not pid:
                continue
            raw = str(row["raw_group_id"] or gid)
            target = f"{pid}::{raw}"
            if target == gid:
                continue
            exists = conn.execute("SELECT * FROM groups WHERE group_id=?", (target,)).fetchone()
            if exists:
                # merge metadata: keep canonical, fill blanks from legacy, keep enabled if either enabled
                alias = exists["alias"] or row["alias"] or ""
                remote = exists["remote_name"] or row["remote_name"] or ""
                enabled = 1 if (exists["enabled"] or row["enabled"]) else 0
                conn.execute("UPDATE groups SET alias=?, remote_name=?, enabled=?, raw_group_id=COALESCE(NULLIF(raw_group_id,''), ?) WHERE group_id=?",
                             (alias, remote, enabled, raw, target))
            else:
                conn.execute("UPDATE groups SET group_id=?, raw_group_id=COALESCE(NULLIF(raw_group_id,''), ?) WHERE group_id=?",
                             (target, raw, gid))
            # move child rows; conflict rows on canonical are kept, legacy duplicates removed
            for tbl in tables:
                cols = {c["name"] for c in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
                if "group_id" not in cols:
                    continue
                try:
                    conn.execute(f"UPDATE OR IGNORE {tbl} SET group_id=? WHERE group_id=?", (target, gid))
                    conn.execute(f"DELETE FROM {tbl} WHERE group_id=?", (gid,))
                except Exception:
                    pass
            if exists:
                conn.execute("DELETE FROM groups WHERE group_id=?", (gid,))
            changed += 1
        return changed
    def set_meta(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute("INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                         (str(key), str(value)))
            conn.commit()
    def get_meta(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default
    def get_setting(self, key: str, default: Any = None) -> Any:
        return self._get_kv("settings", key, default)
    def set_setting(self, key: str, value: Any) -> None:
        self._set_kv("settings", key, value)
    def all_settings(self) -> dict[str, Any]:
        return self._all_kv("settings")
    def get_group_setting(self, group_id: str, key: str, default: Any = None) -> Any:
        group_id = self.canonical_gid(group_id)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM group_settings WHERE group_id = ? AND key = ?", (group_id, key)
            ).fetchone()
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except Exception:
            return default
    def set_group_setting(self, group_id: str, key: str, value: Any) -> None:
        group_id = self.canonical_gid(group_id)
        if not isinstance(key, str) or not key or len(key) > 80:
            raise ValueError("invalid setting key")
        raw = json.dumps(value, ensure_ascii=False)
        if len(raw) > 4096:
            raise ValueError("setting value too large")
        cache = getattr(self, "_group_settings_cache", None)
        if cache is not None:
            cache.pop(str(group_id), None)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO group_settings(group_id, key, value) VALUES(?, ?, ?) "
                "ON CONFLICT(group_id, key) DO UPDATE SET value = excluded.value",
                (str(group_id), key, raw),
            )
            conn.commit()
    def clear_group_settings(self, group_id: str) -> int:
        group_id = self.canonical_gid(group_id)
        cache = getattr(self, "_group_settings_cache", None)
        if cache is not None: cache.pop(str(group_id), None)
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM group_settings WHERE group_id=?", (str(group_id),)); conn.commit(); return cur.rowcount
    def all_group_settings(self, group_id: str) -> dict[str, Any]:
        group_id = self.canonical_gid(group_id)
        gid = str(group_id)
        cache = getattr(self, "_group_settings_cache", None)
        if cache is None:
            cache = {}; self._group_settings_cache = cache
        now = time.monotonic()
        hit = cache.get(gid)
        if hit and hit[0] > now:
            return dict(hit[1])
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT key, value FROM group_settings WHERE group_id = ? ORDER BY key", (gid,)
            ).fetchall()
        data = self._rows_to_dict(rows)
        cache[gid] = (now + 15, data)
        return dict(data)
    def _get_kv(self, table: str, key: str, default: Any) -> Any:
        with self._connect() as conn:
            row = conn.execute(f"SELECT value FROM {table} WHERE key = ?", (key,)).fetchone()
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except Exception:
            return default
    def _set_kv(self, table: str, key: str, value: Any) -> None:
        if not isinstance(key, str) or not key or len(key) > 80:
            raise ValueError("invalid setting key")
        raw = json.dumps(value, ensure_ascii=False)
        if len(raw) > 4096:
            raise ValueError("setting value too large")
        with self._connect() as conn:
            conn.execute(
                f"INSERT INTO {table}(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, raw),
            )
            conn.commit()
    def _all_kv(self, table: str) -> dict[str, Any]:
        with self._connect() as conn:
            rows = conn.execute(f"SELECT key, value FROM {table} ORDER BY key").fetchall()
        return self._rows_to_dict(rows)
    @staticmethod
    def _rows_to_dict(rows) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for row in rows:
            try:
                out[row["key"]] = json.loads(row["value"])
            except Exception:
                out[row["key"]] = None
        return out
    def quick_check(self) -> bool:
        """执行 SQLite quick_check，供自检页面判断数据库健康状态。"""
        with self._connect() as conn:
            row = conn.execute("PRAGMA quick_check").fetchone()
            return bool(row and str(row[0]).lower() == "ok")
    def repair(self) -> dict:
        """Lightweight integrity check + vacuum; safe to run at any time."""
        out = {"ok": True, "integrity": "unknown", "vacuumed": False}
        with self._connect() as conn:
            try:
                row = conn.execute("PRAGMA integrity_check").fetchone()
                out["integrity"] = str(row[0]) if row else "unknown"
                out["ok"] = out["integrity"] == "ok"
            except Exception as exc:
                out["integrity"] = type(exc).__name__
                out["ok"] = False
        try:
            with self._connect() as conn:
                conn.execute("VACUUM")
            out["vacuumed"] = True
        except Exception:
            out["vacuumed"] = False
        return out
