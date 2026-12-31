"""每日插件日志文件：保存在 StarTools.get_data_dir() 返回的插件数据目录下 logs/YYYY-MM-DD.log。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock
import re

from .observability import format_log_line


def _astrbot_data_root(data_dir) -> Path:
    # Logs live under this plugin's own data directory.
    return Path(data_dir).resolve()


def _local_ts_to_iso(ts: str) -> str:
    """Convert a local-time log timestamp to a UTC ISO-8601 string."""
    try:
        dt = datetime.strptime(str(ts).strip(), "%Y-%m-%d %H:%M:%S").astimezone()
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return str(ts or "")


class DailyFileLogger:
    """类 DailyFileLogger：day_log 模块的数据/业务对象。"""
    def __init__(self, data_dir, *, subdir: str = "qgm2"):
        self.root = _astrbot_data_root(data_dir) / "logs"
        self._lock = Lock()

    def _file(self, day: str | None = None) -> Path:
        from .timeutil import today_str
        day = day or today_str()
        return self.root / f"{day}.log"

    def write(self, level: str, module: str, message: str, *, bot: str = "-", group: str = "-",
              op: str = "-", result: str = "-", actor: str = "-", content: str = "") -> None:
        try:
            line = format_log_line(level, module, message, bot=bot, group=group, op=op, result=result,
                                   actor=actor, content=content) + "\n"
            with self._lock:
                self.root.mkdir(parents=True, exist_ok=True)
                with self._file().open("a", encoding="utf-8") as f:
                    f.write(line)
        except Exception:
            pass

    def list_files(self, limit: int = 30) -> list[dict]:
        if not self.root.exists(): return []
        files = sorted(self.root.glob("????-??-??.log"), key=lambda p: p.name, reverse=True)[:max(1, min(int(limit), 200))]
        out = []
        for p in files:
            try: out.append({"name": p.name, "size": p.stat().st_size, "mtime": p.stat().st_mtime})
            except Exception: pass
        return out

    def current_path(self) -> Path:
        return self._file()

    _NEW_RE = re.compile(r"^\[(.*?)\] \[(.*?)\] \[功能：(.*?)\] \[机器人：(.*?)\] \[群：(.*?)\] \[人员：(.*?)\] 操作：(.*?) \| 内容：(.*?) \| 结果：(.*)$")
    _OLD_RE = re.compile(r"^\[(.*?)\] \[(.*?)\] bot=(.*?) group=(.*?) feature=(.*?) op=(.*?) result=(.*?) \| (.*)$")

    def parse_line(self, line: str, key: str = "") -> dict:
        """兼容解析新旧两种日志行，统一返回中文结构化字段。"""
        from .observability import module_label, level_label, result_label, translate_audit_message
        raw = str(line or "")
        m = self._NEW_RE.match(raw)
        if m:
            ts, lvl_cn, feat_cn, bot, grp, actor, act, content, res_cn = m.groups()
            # 新格式里功能/级别已经是中文，raw 字段保存中文展示值并附加 label
            return {"index": key or None, "ts": _local_ts_to_iso(ts), "level": lvl_cn.strip(), "module": feat_cn.strip(),
                    "module_label": feat_cn.strip(), "message": content.strip(), "content": content.strip(),
                    "bot": bot.strip(), "group": grp.strip(), "actor": actor.strip(), "op": act.strip(),
                    "action_label": act.strip(), "result": res_cn.strip(), "result_label": res_cn.strip(),
                    "level_label": lvl_cn.strip(), "text": raw}
        m = self._OLD_RE.match(raw)
        if m:
            ts, lvl, bot, grp, feat, op, res, msg = m.groups()
            try:
                act_cn, content_cn = translate_audit_message(feat.strip(), msg)
            except Exception:
                act_cn, content_cn = op.strip(), msg
            return {"index": key or None, "ts": _local_ts_to_iso(ts), "level": lvl.strip(), "module": feat.strip(),
                    "module_label": module_label(feat.strip()), "message": msg, "content": content_cn,
                    "bot": bot.strip(), "group": grp.strip(), "actor": "-", "op": op.strip(),
                    "action_label": act_cn, "result": res.strip(), "result_label": result_label(res.strip()),
                    "level_label": level_label(lvl.strip()), "text": raw}
        return {"index": key or None, "ts": "", "level": "INFO", "module": "log", "module_label": "日志",
                "message": raw, "content": raw, "bot": "-", "group": "-", "actor": "-", "op": "-",
                "result": "-", "text": raw}

    def search_entries(self, *, level: str = "", q: str = "", feature: str = "", bot: str = "", group: str = "",
                       day: str = "", limit: int = 200) -> list[dict]:
        limit = max(1, min(int(limit), 500))
        if day:
            files = [self._file(day)]
        else:
            files = sorted(self.root.glob("????-??-??.log"), key=lambda p: p.name, reverse=True) if self.root.exists() else []
        level = str(level or "").upper(); q = str(q or "").lower(); feature = str(feature or "").lower()
        bot = str(bot or "").lower(); group = str(group or "").lower()
        out = []
        for fp in files:
            if not fp.is_file() or fp.is_symlink(): continue
            try:
                lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
            except Exception:
                continue
            for i, line in enumerate(reversed(lines)):
                e = self.parse_line(line, f"file-{fp.stem}-{len(lines)-i}")
                if level and str(e.get("level", "")).upper() != level and not (level == "WARN" and str(e.get("level", "")).upper() == "WARNING"):
                    continue
                if feature and feature not in str(e.get("module", "")).lower(): continue
                if bot and bot not in str(e.get("bot", "")).lower(): continue
                if group and group not in str(e.get("group", "")).lower(): continue
                if q and q not in str(line).lower(): continue
                out.append(e)
                if len(out) >= limit: return out
        return out

    def read_entries(self, limit: int = 200, day: str | None = None) -> list[dict]:
        p = self._file(day)
        if not p.is_file() or p.is_symlink(): return []
        try: lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()[-max(1, min(int(limit), 500)):]
        except Exception: return []
        return [self.parse_line(line, f"file-{i}") for i, line in enumerate(lines)]

    def read(self, name: str, max_bytes: int = 200000) -> str | None:
        base = str(name or "").strip()
        if not base or Path(base).name != base or not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.log", base):
            return None
        p = (self.root / base).resolve()
        try: p.relative_to(self.root.resolve())
        except ValueError: return None
        if not p.is_file() or p.is_symlink(): return None
        return p.read_text(encoding="utf-8", errors="ignore")[-max_bytes:]

    def delete(self, name: str) -> bool:
        base = str(name or "").strip()
        if not base or Path(base).name != base or not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.log", base):
            return False
        p = (self.root / base).resolve()
        try: p.relative_to(self.root.resolve())
        except ValueError: return False
        if not p.is_file() or p.is_symlink(): return False
        try: p.unlink(); return True
        except Exception: return False

    def clear_all(self) -> int:
        n = 0
        if not self.root.exists(): return 0
        with self._lock:
            for p in self.root.glob("????-??-??.log"):
                if p.is_file() and not p.is_symlink():
                    try: p.unlink(); n += 1
                    except Exception: pass
        return n

    def prune(self, keep_days: int = 14) -> int:
        keep_days = max(1, int(keep_days))
        cutoff = datetime.now() - timedelta(days=keep_days)
        n = 0
        if not self.root.exists(): return 0
        with self._lock:
            for p in self.root.glob("????-??-??.log"):
                try:
                    if datetime.fromtimestamp(p.stat().st_mtime) < cutoff:
                        p.unlink(); n += 1
                except Exception:
                    pass
        return n
