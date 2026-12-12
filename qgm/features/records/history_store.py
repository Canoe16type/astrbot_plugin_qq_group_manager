"""禁言 / 撤回分组历史的统一存储。

只负责文件格式、读取、原子写和到期状态折算；业务动作仍在 features 层。
"""

from __future__ import annotations

import time
from typing import Any

from ...kernel.storage import read_json, write_json_atomic


def load_grouped(path: str) -> tuple[dict[str, list], int]:
    """读取 {seq, records} 格式的分组历史；坏文件按空历史处理。"""
    data = read_json(path, default={}) or {}
    if not isinstance(data, dict):
        return {}, 0
    records = data.get("records") or {}
    if not isinstance(records, dict):
        records = {}
    grouped = {str(k): v for k, v in records.items() if isinstance(v, list)}
    try:
        seq = int(data.get("seq", 0) or 0)
    except (TypeError, ValueError):
        seq = 0
    return grouped, seq


def save_grouped(path: str, seq: int, records: dict[str, list]) -> None:
    write_json_atomic(path, {"seq": int(seq), "records": records})


def make_recall_record(seq: int, group_openid: str, platform_id: str, message_id: str,
                       content: str, source: str, operator: str, operator_name: str = "",
                       event_id: str = "", target_openid: str = "", target_name: str = "") -> dict:
    return {
        "id": seq, "group_openid": group_openid, "platform_id": platform_id,
        "message_id": message_id, "event_id": event_id or "",
        "target_openid": target_openid or "", "target_name": target_name or "",
        "content": content or "", "source": source,
        "recalled_at": int(time.time()), "operator": operator,
        "operator_name": operator_name,
    }


def make_mute_record(seq: int, group_openid: str, platform_id: str, member_openid: str,
                     username: str, reason: str, seconds: int, expire_ts: float,
                     operator: str, operator_name: str, fmt_duration,
                     verdict_id: int = 0, source: str = "manual") -> dict:
    return {
        "id": seq, "group_openid": group_openid, "platform_id": platform_id,
        "member_openid": member_openid, "username": username or "未知成员",
        "reason": reason or "", "seconds": int(seconds),
        "duration_text": fmt_duration(int(seconds)), "mute_at": int(time.time()),
        "expire_at": int(expire_ts), "operator": operator,
        "operator_name": operator_name, "status": "active",
        "verdict_id": int(verdict_id or 0), "source": str(source or "manual"),
    }


def append_limited(records: dict[str, list], group: str, rec: dict, limit: int = 0) -> None:
    rows = records.setdefault(group, [])
    rows.append(rec)
    if limit > 0 and len(rows) > limit:
        del rows[: len(rows) - limit]


def effective_mute_status(rec: dict, now: float | None = None) -> str:
    """把到期的 active 折算为 expired；不修改原记录。"""
    status = str(rec.get("status") or "active")
    if status == "active":
        try:
            expire_at = int(rec.get("expire_at") or 0)
        except (TypeError, ValueError):
            expire_at = 0
        if expire_at and (now if now is not None else time.time()) >= expire_at:
            return "expired"
    return status


def sweep_expired(records: dict[str, list], now: float | None = None) -> int:
    """把已到期的 active 原地改为 expired，返回改动条数。"""
    ts = now if now is not None else time.time()
    changed = 0
    for rows in records.values():
        for rec in rows:
            if isinstance(rec, dict) and rec.get("status") == "active" and effective_mute_status(rec, ts) == "expired":
                rec["status"] = "expired"
                changed += 1
    return changed
