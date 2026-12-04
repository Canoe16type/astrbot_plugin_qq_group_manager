"""统一日志事件格式。

目标：所有关键链路使用同一种可搜索格式，便于按组件/动作/群排障。
格式：[组件][动作] key=value key=value
"""

from __future__ import annotations

import logging


def mask_id(value: str, keep_start: int = 6, keep_end: int = 4) -> str:
    s = str(value or "")
    if len(s) <= keep_start + keep_end + 1:
        return s
    return f"{s[:keep_start]}…{s[-keep_end:]}"


def preview(value: str, limit: int = 160) -> str:
    s = str(value or "").replace("\n", " ").replace("\r", " ").strip()
    return s if len(s) <= limit else s[:limit] + "…"


def event(logger: logging.Logger, level: int, component: str, action: str,
          reason: str = "", **fields) -> None:
    parts = [f"[{component}][{action}]"]
    if reason:
        parts.append(f"reason={reason}")
    for key, value in fields.items():
        if value is None or value == "":
            continue
        if key in ("openid", "member", "sender", "target"):
            value = mask_id(value)
        elif key in ("text", "content", "message"):
            value = preview(value)
        parts.append(f"{key}={value}")
    message = " ".join(parts)
    method_name = {
        logging.DEBUG: "debug",
        logging.INFO: "info",
        logging.WARNING: "warning",
        logging.ERROR: "error",
        logging.CRITICAL: "critical",
    }.get(level, "info")
    method = getattr(logger, method_name, None)
    if callable(method):
        method(message)
    else:
        logger.log(level, message)


def debug(logger, component, action, reason="", **fields):
    event(logger, logging.DEBUG, component, action, reason, **fields)


def info(logger, component, action, reason="", **fields):
    event(logger, logging.INFO, component, action, reason, **fields)


def warning(logger, component, action, reason="", **fields):
    event(logger, logging.WARNING, component, action, reason, **fields)


def error(logger, component, action, reason="", **fields):
    event(logger, logging.ERROR, component, action, reason, **fields)
