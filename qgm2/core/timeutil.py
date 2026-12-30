"""统一时间来源：优先读取 AstrBot 配置 timezone（如 Asia/Shanghai）。

写库时间统一为「本地时区 + 偏移」ISO 字符串（如 2026-12-29T13:45:00+0800），
这样按天分组/按天删除直接用日期前缀，前端也能用 Date 正确解析。未配置时退回系统本地时区。
"""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

_TZ = None
_TZ_NAME = ""


def configure_timezone(name: str) -> None:
    global _TZ, _TZ_NAME
    raw = str(name or "").strip()
    if raw and ZoneInfo is not None:
        try:
            _TZ = ZoneInfo(raw); _TZ_NAME = raw; return
        except Exception:
            pass
    _TZ = None
    _TZ_NAME = datetime.now().astimezone().tzname() or "local"


def configure_from_astrbot(context, umo: str = "") -> None:
    """从 AstrBot 生效配置读取 timezone；失败时保持系统本地时区。"""
    try:
        cfg = context.get_config(umo=umo) if (context is not None and umo) else context.get_config()
        if isinstance(cfg, dict) and cfg.get("timezone"):
            configure_timezone(cfg.get("timezone"))
    except Exception:
        try:
            cfg = context.get_config() if context is not None else None
            if isinstance(cfg, dict) and cfg.get("timezone"):
                configure_timezone(cfg.get("timezone"))
        except Exception:
            pass


def timezone_name() -> str:
    if _TZ_NAME:
        return _TZ_NAME
    return datetime.now().astimezone().tzname() or "local"


def now_local() -> datetime:
    if _TZ is not None:
        return datetime.now(_TZ)
    return datetime.now().astimezone()


def now_str() -> str:
    return now_local().strftime("%Y-%m-%d %H:%M:%S")


def iso_from_datetime(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S%z")


def now_iso() -> str:
    return iso_from_datetime(now_local())


def iso_from_epoch(epoch: float) -> str:
    if _TZ is not None:
        return iso_from_datetime(datetime.fromtimestamp(float(epoch), _TZ))
    return iso_from_datetime(datetime.fromtimestamp(float(epoch)).astimezone())


def today_str() -> str:
    return now_local().strftime("%Y-%m-%d")


def local_day_start_iso(days_back: int = 0) -> str:
    d = now_local() - timedelta(days=days_back)
    return d.strftime("%Y-%m-%dT00:00:00%z")


def sqlite_tz_modifier() -> str:
    """SQLite unixepoch 转本地日期时使用的分钟偏移修饰符。"""
    try:
        off = now_local().utcoffset()
        minutes = int(off.total_seconds() // 60) if off else 0
        return f"{minutes:+d} minutes"
    except Exception:
        return "+0 minutes"
