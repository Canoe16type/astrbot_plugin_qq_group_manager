"""全面自检与一键修复。

run_selfcheck() 只读检查插件运行所需的环境、SQLite 结构、词库/模板/设置一致性、
备份/日志目录、权限配置等；run_repair() 执行安全的幂等修复动作：
备份 → 重建缺失结构 → 合并旧群 ID → 清理孤儿数据 → 词库 JSON→SQL → 清理无效设置/模板
→ 清理过期记录/日志/备份 → 证据清理 → 完整性校验+VACUUM。
"""
from __future__ import annotations

import shutil
import sqlite3
import sys
import time
from pathlib import Path

from .storage import SQLiteStore

REQUIRED_TABLES = ("groups", "settings", "group_settings", "members", "rules", "join_requests",
                   "verdicts", "penalties", "appeals", "evidence", "daily_traffic", "lexicons",
                   "lexicon_entries", "templates", "admins", "audit_log", "legacy_records")
ORPHAN_TABLES = ("group_settings", "members", "rules", "join_requests", "verdicts", "penalties",
                 "appeals", "evidence", "daily_traffic", "templates", "admins")


def _c(code: str, title: str, status: str, detail: str, action: str = "") -> dict:
    return {"code": code, "title": title, "status": status, "detail": detail, "action": action}


def _plugin_root() -> Path:
    return Path(__file__).resolve().parents[2]


def run_selfcheck(store: SQLiteStore | None, data_dir: Path | None = None) -> list[dict[str, object]]:
    checks: list[dict] = []
    # ---- 1. 运行环境 ----
    py_ok = sys.version_info >= (3, 12)
    checks.append(_c("python", "Python 版本", "ok" if py_ok else "blocking",
                     f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}（要求 3.12）",
                     "" if py_ok else "请使用 Python 3.12 运行 AstrBot"))
    # ---- 2. 目录可写性/空间 ----
    if data_dir is not None:
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            probe = data_dir / ".qgm2_write_test"
            probe.write_text("ok", encoding="utf-8"); probe.unlink()
            checks.append(_c("data_dir", "数据目录", "ok", f"可读写（{data_dir.name}）"))
        except Exception as exc:
            checks.append(_c("data_dir", "数据目录", "blocking", f"不可写：{type(exc).__name__}", "请检查插件数据目录权限"))
        try:
            du = shutil.disk_usage(str(data_dir))
            free_mb = du.free / 1024 / 1024
            checks.append(_c("disk", "磁盘空间", "ok" if free_mb >= 100 else "warn",
                             f"剩余 {free_mb:.1f} MB" + ("" if free_mb >= 100 else "（建议至少 100 MB）"),
                             "" if free_mb >= 100 else "请清理磁盘空间"))
        except Exception:
            pass
        for name, sub, title in (("logs", "logs", "日志目录"), ("backups", "backups", "备份目录"),
                                 ("evidence", "evidence", "证据目录")):
            try:
                p = data_dir / sub; p.mkdir(parents=True, exist_ok=True)
                t = p / ".w"
                t.write_text("1", encoding="utf-8"); t.unlink()
                checks.append(_c(name + "_dir", title, "ok", "可读写"))
            except Exception as exc:
                checks.append(_c(name + "_dir", title, "warn", f"不可写：{type(exc).__name__}", "请检查目录权限"))
    # ---- 3. SQLite 基础 ----
    if store is None:
        checks.append(_c("sqlite", "SQLite", "blocking", "当前 Python 缺少 sqlite3，数据库功能暂停", "请使用 AstrBot 官方 Python"))
        return checks
    try:
        ok = store.quick_check()
        checks.append(_c("sqlite", "SQLite 完整性", "ok" if ok else "blocking",
                         "quick_check=ok" if ok else "完整性检查失败", "" if ok else "请执行一键修复或从备份恢复"))
    except Exception as exc:
        checks.append(_c("sqlite", "SQLite 完整性", "blocking", f"检查失败：{type(exc).__name__}", "请检查数据目录"))
        return checks
    ver = str(store.get_meta("schema_version", "") or "")
    checks.append(_c("schema", "数据库 schema", "ok" if ver == "2" else "blocking",
                     f"schema_version={ver or 'unknown'}（要求 2）",
                     "" if ver == "2" else "请执行一键修复或 1.x 迁移"))
    try:
        with store._connect() as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            missing = [t for t in REQUIRED_TABLES if t not in tables]
            checks.append(_c("tables", "数据表结构", "blocking" if missing else "ok",
                             ("缺少表：" + ",".join(missing)) if missing else f"{len(REQUIRED_TABLES)} 张核心表齐全",
                             "请执行一键修复重建缺失结构" if missing else ""))
            # 数据规模
            cnt = {}
            for t in ("groups", "members", "rules", "verdicts", "penalties", "appeals", "templates", "lexicons", "audit_log", "legacy_records"):
                try: cnt[t] = int(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
                except Exception: cnt[t] = 0
            checks.append(_c("counts", "数据规模", "ok",
                             f"群{cnt['groups']} 成员{cnt['members']} 群规{cnt['rules']} 判定{cnt['verdicts']} 处罚{cnt['penalties']} 申诉{cnt['appeals']} 词库{cnt['lexicons']} 审计{cnt['audit_log']}"))
            # 待办数量
            try:
                todo = int(conn.execute("SELECT COUNT(*) FROM verdicts WHERE result='violation' AND executed=0 AND dry_run=0 AND action IN ('pending','pending_review') AND COALESCE(skipped_reason,'') NOT IN ('unattributed','dry_run','manual_dismiss')").fetchone()[0])
                checks.append(_c("todo", "待办队列", "ok" if todo < 20 else "warn", f"当前待人工处理 {todo} 条",
                                 "请到控制台待办队列处理" if todo >= 20 else ""))
            except Exception:
                pass
            # 旧格式群 ID / 未绑定机器人
            try:
                legacy = int(conn.execute("SELECT COUNT(*) FROM groups WHERE group_id NOT LIKE '%::%' AND COALESCE(platform_id,'')!=''").fetchone()[0])
                checks.append(_c("group_ids", "群 ID 规范", "ok" if legacy == 0 else "warn",
                                 f"发现 {legacy} 个旧格式群记录" if legacy else "全部为 机器人::群 规范 ID",
                                 "一键修复会自动合并" if legacy else ""))
            except Exception:
                pass
            try:
                unbound = int(conn.execute("SELECT COUNT(*) FROM groups WHERE COALESCE(platform_id,'')=''").fetchone()[0])
                checks.append(_c("group_bots", "群机器人绑定", "ok" if unbound == 0 else "warn",
                                 f"{unbound} 个群未绑定机器人平台" if unbound else "全部群均已绑定机器人",
                                 "请让机器人接入群或重新同步群列表" if unbound else ""))
            except Exception:
                pass
            # 孤儿数据
            orphans = 0
            for t in ORPHAN_TABLES:
                if t not in tables:
                    continue
                try:
                    orphans += int(conn.execute(f"SELECT COUNT(*) FROM {t} WHERE group_id!='' AND group_id NOT IN (SELECT group_id FROM groups)").fetchone()[0])
                except Exception:
                    pass
            checks.append(_c("orphans", "孤儿数据", "ok" if orphans == 0 else "warn",
                             f"发现 {orphans} 条无归属群数据" if orphans else "无孤儿数据",
                             "一键修复会清理" if orphans else ""))
            # 词库 SQL 一致性
            try:
                leftover = int(conn.execute("SELECT COUNT(*) FROM lexicons WHERE data_json LIKE '%\"words\"%' OR data_json LIKE '%\"patterns\"%'").fetchone()[0])
                orphan_lex = int(conn.execute("SELECT COUNT(*) FROM lexicon_entries WHERE lexicon_id NOT IN (SELECT id FROM lexicons)").fetchone()[0])
                empty_lex = int(conn.execute("SELECT COUNT(*) FROM lexicons l WHERE NOT EXISTS (SELECT 1 FROM lexicon_entries e WHERE e.lexicon_id=l.id)").fetchone()[0])
                st = "ok" if (leftover == 0 and orphan_lex == 0) else "warn"
                checks.append(_c("lexicon_sql", "词库 SQL 结构", st,
                                 f"未转换 {leftover} / 孤儿词条 {orphan_lex} / 空词库 {empty_lex}",
                                 "一键修复会转换并清理" if st != "ok" else ""))
            except Exception:
                pass
            # 无效设置
            try:
                from .settings import GLOBAL_SCHEMA, GROUP_SCHEMA, INTERNAL_SETTING_KEYS
                bad_global = 0; bad_group = 0
                for r in conn.execute("SELECT key FROM settings").fetchall():
                    if r[0] not in GLOBAL_SCHEMA and r[0] not in INTERNAL_SETTING_KEYS:
                        bad_global += 1
                for r in conn.execute("SELECT key FROM group_settings").fetchall():
                    if r[0] not in GROUP_SCHEMA and r[0] != "member_group_prefs":
                        bad_group += 1
                st = "ok" if (bad_global == 0 and bad_group == 0) else "warn"
                checks.append(_c("settings_keys", "配置项合法性", st,
                                 f"未知全局项 {bad_global} / 未知群设置 {bad_group}",
                                 "一键修复会清理" if st != "ok" else ""))
            except Exception:
                pass
            # 模板覆盖合法性
            try:
                from .templates import validate_template_fields, DEFAULT_TEMPLATES
                bad_tpl = 0; total_override = 0
                for r in conn.execute("SELECT key, type, content, image_json FROM templates").fetchall():
                    total_override += 1
                    try:
                        validate_template_fields(r["type"], r["content"], json_loads_or_empty(r["image_json"]))
                    except Exception:
                        bad_tpl += 1
                checks.append(_c("templates", "消息模板覆盖", "ok" if bad_tpl == 0 else "warn",
                                 f"覆盖 {total_override} 条，异常 {bad_tpl} 条",
                                 "一键修复会移除异常覆盖" if bad_tpl else ""))
            except Exception:
                pass
    except Exception as exc:
        checks.append(_c("db_inspect", "数据库巡检", "warn", f"巡检异常：{type(exc).__name__}"))
    # ---- 4. 设置与功能配置 ----
    try:
        st = store.all_settings() if hasattr(store, "all_settings") else {}
        if not (st.get("admin_openids") or st.get("admin_use_astrbot_admin", True) or st.get("admin_use_qq_role", True)):
            checks.append(_c("admin", "管理员权限", "warn", "没有可用的管理员判定方式", "请在全局设置配置管理员或开启群角色判定"))
        else:
            checks.append(_c("admin", "管理员权限", "ok", "已配置管理员判定方式"))
        model = str(st.get("default_model") or st.get("fallback_model") or "").strip()
        need_model = False
        try:
            with store._connect() as conn:
                need_model = bool(int(conn.execute("SELECT COUNT(*) FROM group_settings WHERE key='enable_model' AND value IN ('true','1','True')").fetchone()[0]))
        except Exception:
            pass
        if need_model and not model:
            checks.append(_c("model", "审核模型", "warn", "有群开启了模型审核，但未配置默认模型", "在全局设置填写默认模型或关闭模型审核"))
        else:
            checks.append(_c("model", "审核模型", "ok", "模型配置正常" if model else "未配置模型（仅关键词/词库审核）"))
        if int(st.get("lexicon_upstream_update_hours") or 0) > 0 and not str(st.get("lexicon_upstream_url") or "").strip():
            checks.append(_c("lexicon_upstream", "词库上游", "warn", "开启了自动更新但未填写上游地址", "填写词库上游地址或关闭自动更新"))
        else:
            checks.append(_c("lexicon_upstream", "词库上游", "ok", "配置合理"))
    except Exception:
        pass
    # ---- 5. 备份与日志 ----
    if data_dir is not None:
        try:
            from .backup import list_backups
            baks = list_backups(Path(data_dir) / "backups")
            if not baks:
                checks.append(_c("backups", "数据备份", "warn", "尚无备份", "一键修复会创建备份，也建议开启自动备份"))
            else:
                age_days = (time.time() - float(baks[0].get("created_at") or 0)) / 86400
                checks.append(_c("backups", "数据备份", "ok" if age_days <= 7 else "warn",
                                 f"共 {len(baks)} 份，最新 {age_days:.1f} 天前",
                                 "" if age_days <= 7 else "建议创建一次新备份"))
        except Exception:
            pass
        try:
            logs_dir = Path(data_dir) / "logs"
            files = [p for p in logs_dir.glob("*.log")] if logs_dir.exists() else []
            total_mb = sum(p.stat().st_size for p in files if p.exists()) / 1024 / 1024
            checks.append(_c("logs", "日志文件", "ok" if total_mb < 200 else "warn",
                             f"{len(files)} 个文件 / {total_mb:.1f} MB",
                             "可在系统页清理或一键修复裁剪" if total_mb >= 200 else ""))
        except Exception:
            pass
        # 证据
        try:
            ev = store.evidence_stats()
            checks.append(_c("evidence", "证据库", "ok", f"{ev.get('files', 0)} 个文件 / {ev.get('total_bytes', 0) / 1024 / 1024:.1f} MB"))
        except Exception:
            pass
        # 内置词库文件
        try:
            builtin_dir = _plugin_root() / "lexicons"
            files = list(builtin_dir.glob("*.json")) if builtin_dir.is_dir() else []
            checks.append(_c("builtin_lexicons", "内置词库文件", "ok" if files else "warn",
                             f"检测到 {len(files)} 个内置词库 JSON" if files else "未找到内置词库文件",
                             "一键修复会尝试重新导入" if not files else ""))
        except Exception:
            pass
    try:
        rss_kb = 0
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                rss_kb = int(line.split()[1]); break
        rss_mb = round(rss_kb / 1024.0, 1)
        checks.append({"code": "memory", "title": "进程内存占用", "status": ("warn" if rss_mb > 1536 else "ok"),
                       "detail": f"当前进程 RSS {rss_mb} MB（仅统计本进程，常驻缓存均有上限）",
                       "action": ("建议检查其他插件或降低缓存/日志上限" if rss_mb > 1536 else "无需处理")})
    except Exception:
        pass
    return checks


def json_loads_or_empty(text: str):
    import json
    try:
        return json.loads(text or "{}")
    except Exception:
        return {}


def run_repair(store: SQLiteStore | None, data_dir: Path | None = None, *, log_buffer=None,
               day_log=None, evidence=None) -> dict:
    """One-click safe repair. Returns {ok, actions:[{name,ok,detail}], after: checks}."""
    actions: list[dict] = []

    def act(name: str, ok: bool, detail: str = ""):
        actions.append({"name": name, "ok": bool(ok), "detail": str(detail)[:200]})

    if data_dir is not None:
        for sub in ("logs", "backups", "evidence"):
            try:
                (Path(data_dir) / sub).mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
    if store is None:
        act("数据库", False, "SQLite 不可用")
        return {"ok": False, "actions": actions, "after": run_selfcheck(store, data_dir)}
    # 修复前备份
    if data_dir is not None:
        try:
            from .backup import backup_sqlite
            info = backup_sqlite(store, Path(data_dir) / "backups", kind="repair", reason="before_repair")
            act("修复前备份", True, info.get("name", ""))
        except Exception as exc:
            act("修复前备份", False, f"{type(exc).__name__}")
    # 重建/规范结构（init 内含列补齐、词库 JSON→SQL、旧群 ID 合并）
    try:
        store.init()
        act("数据库结构检查与升级", True, "已确保核心表与列存在")
    except Exception as exc:
        act("数据库结构检查与升级", False, f"{type(exc).__name__}: {str(exc)[:80]}")
    try:
        with store._connect() as conn:
            # 合并旧群 ID（单独再跑一次，兼容当前连接）
            merged = store._canonicalize_legacy_groups(conn)
            # 清理孤儿群数据
            orphan = 0
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            for t in ORPHAN_TABLES:
                if t in tables:
                    cur = conn.execute(f"DELETE FROM {t} WHERE group_id!='' AND group_id NOT IN (SELECT group_id FROM groups)")
                    orphan += int(cur.rowcount or 0)
            # 词库 JSON→SQL 残留转换 + 清理孤儿词条
            lex_conv = store._migrate_lexicons_to_tables(conn)
            cur = conn.execute("DELETE FROM lexicon_entries WHERE lexicon_id NOT IN (SELECT id FROM lexicons)")
            lex_orphan = int(cur.rowcount or 0)
            # 清理未知配置项
            from .settings import GLOBAL_SCHEMA, GROUP_SCHEMA, INTERNAL_SETTING_KEYS
            bad_global = 0; bad_group = 0
            for r in conn.execute("SELECT key FROM settings").fetchall():
                if r[0] not in GLOBAL_SCHEMA and r[0] not in INTERNAL_SETTING_KEYS:
                    conn.execute("DELETE FROM settings WHERE key=?", (r[0],)); bad_global += 1
            for r in conn.execute("SELECT DISTINCT key FROM group_settings").fetchall():
                if r[0] not in GROUP_SCHEMA and r[0] != "member_group_prefs":
                    conn.execute("DELETE FROM group_settings WHERE key=?", (r[0],)); bad_group += 1
            # 清理非法模板覆盖
            bad_tpl = 0
            try:
                from .templates import validate_template_fields
                for r in conn.execute("SELECT id, key, type, content, image_json FROM templates").fetchall():
                    try:
                        validate_template_fields(r["type"], r["content"], json_loads_or_empty(r["image_json"]))
                    except Exception:
                        conn.execute("DELETE FROM templates WHERE id=?", (r["id"],)); bad_tpl += 1
            except Exception:
                pass
            conn.commit()
        act("合并旧格式群 ID", True, f"{merged} 个")
        act("清理孤儿数据", True, f"{orphan} 条")
        act("词库结构修正", True, f"转换 {lex_conv}，清理孤儿词条 {lex_orphan}")
        act("清理无效配置/模板", True, f"全局 {bad_global} / 群 {bad_group} / 模板 {bad_tpl}")
    except Exception as exc:
        act("数据清理", False, f"{type(exc).__name__}: {str(exc)[:80]}")
    # 重新导入内置默认词库
    try:
        from .lexicon import seed_builtin_lexicons
        n = seed_builtin_lexicons(store, _plugin_root() / "lexicons")
        act("内置词库检查", True, f"新导入 {n} 个")
    except Exception as exc:
        act("内置词库检查", False, f"{type(exc).__name__}")
    # 过期数据清理
    try:
        cfg = store.all_settings() if hasattr(store, "all_settings") else {}
        removed_v = store.prune_old_verdicts(int(cfg.get("verdict_retention_days") or 30))
        trimmed = store.trim_verdicts(int(cfg.get("verdict_max_records") or 0))
        removed_a = store.prune_old_audit(int(cfg.get("audit_retention_days") or 90))
        act("清理过期判定/审计", True, f"判定 {removed_v}/{trimmed}，审计 {removed_a}")
    except Exception as exc:
        act("清理过期判定/审计", False, f"{type(exc).__name__}")
    if day_log is not None:
        try:
            n = day_log.prune(int(store.all_settings().get("log_retention_days") or 14))
            act("清理过期日志文件", True, f"删除 {n} 个")
        except Exception as exc:
            act("清理过期日志文件", False, f"{type(exc).__name__}")
    if evidence is not None:
        try:
            res = evidence.cleanup()
            act("清理过期证据", True, f"删除 {res.get('removed', 0)} 个")
        except Exception as exc:
            act("清理过期证据", False, f"{type(exc).__name__}")
    if data_dir is not None:
        try:
            from .backup import prune_backups
            res = prune_backups(Path(data_dir) / "backups",
                                int(store.all_settings().get("backup_retention_days") or 7), 20)
            act("轮转旧备份", True, f"删除 {res.get('removed', 0)} 份，保留 {res.get('kept', 0)} 份")
        except Exception as exc:
            act("轮转旧备份", False, f"{type(exc).__name__}")
    # 最后完整性检查 + VACUUM
    try:
        res = store.repair()
        act("完整性校验 + VACUUM", bool(res.get("ok")), f"integrity={res.get('integrity')} vacuum={res.get('vacuumed')}")
        overall = bool(res.get("ok"))
    except Exception as exc:
        act("完整性校验 + VACUUM", False, f"{type(exc).__name__}")
        overall = False
    if log_buffer is not None:
        try:
            log_buffer.add("INFO", "maintenance", f"repair done actions={len(actions)} ok={overall}", result="ok" if overall else "failed")
        except Exception:
            pass
    return {"ok": overall, "actions": actions, "after": run_selfcheck(store, data_dir)}
