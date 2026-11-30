"""处罚记录的纯格式化/判断函数。"""

from __future__ import annotations


def is_punishable(v: dict) -> bool:
    """这条记录是否属于「可撤销的处罚」。"""
    return (bool(v.get("violation"))
            and (bool(v.get("executed")) or str(v.get("action") or "") in ("warn", "recall", "mute"))
            and not v.get("revoked"))


def punish_text(rec: dict, fmt_duration) -> str:
    """把一条记录的原处罚描述成人话，供撤销回执使用。"""
    action = str(rec.get("action") or "")
    secs = int(rec.get("ban_seconds") or 0)
    if action == "mute" or secs:
        return f"禁言 {fmt_duration(secs)}（记录 #{rec.get('id')}）"
    if action == "recall" or rec.get("executed"):
        return f"撤回消息（记录 #{rec.get('id')}）"
    if action == "warn":
        return f"警告（记录 #{rec.get('id')}）"
    return f"无处罚（记录 #{rec.get('id')}）"
