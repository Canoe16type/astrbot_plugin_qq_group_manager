"""QQ official inline keyboard helpers for join approval buttons."""
from __future__ import annotations
import base64
import hashlib
import json

PREFIX = "qgm2:ja:1:"
APPEAL_PREFIX = "qgm2:appeal:"
APPEAL_AI_PREFIX = "qgm2:appeal:ai:"
APPEAL_ADMIN_PREFIX = "qgm2:appeal:admin:"
OP_APPROVE = "a"
OP_DECLINE = "d"
LABEL_MAX = 10
DATA_MAX = 512
MAX_ROWS = 5


def _b64e(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


def _b64d(text: str) -> str:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)).decode("utf-8")


def encode_join_action(op: str, member_openid: str, stamp: str = "") -> str:
    raw = json.dumps({"o": str(op)[:1], "m": str(member_openid or ""), "t": str(stamp or "")},
                     ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return (PREFIX + _b64e(raw))[:DATA_MAX]


def encode_join_button_id(op: str, member_openid: str) -> str:
    """把动作与成员编码进按钮 ID；QQ 要求 id 仅字母数字（<=64）：qgm2a<openid> / qgm2d<openid>。

    QQ 官方 member_openid 为十六进制字符串；若出现非字母数字，则退化为稳定短哈希映射（仅当前进程内）
    不常用，但保证按钮 id 合法。
    """
    op = OP_APPROVE if str(op)[:1] == OP_APPROVE else OP_DECLINE
    member = str(member_openid or "").strip()
    clean = "".join(ch for ch in member if ch.isalnum())
    if clean == member and len(clean) <= 60:
        token = clean
    else:
        token = hashlib.sha1(member.encode("utf-8")).hexdigest()[:32]
        _JOIN_ID_MAP[token] = member
    return f"qgm2{op}{token}"[:64]


_JOIN_ID_MAP: dict[str, str] = {}


def parse_join_button_id(button_id: str) -> dict | None:
    """解析新按钮 ID（qgm2a/qgm2d + openid）及兼容旧 qgm2_a_<base64> 格式。"""
    text = str(button_id or "").strip()
    if text.startswith("qgm2_") and len(text) > 8 and text[5:6] in (OP_APPROVE, OP_DECLINE) and text[6:7] == "_":
        op, token = text[5], text[7:]
        try: member = _b64d(token).strip()
        except Exception: return None
        if member: return {"op": op, "member_openid": member, "stamp": ""}
    import re as _re
    m = _re.match(r'^qgm2([ad])([A-Za-z0-9]{8,60})$', text)
    if not m:
        return None
    op, token = m.group(1), m.group(2)
    member = _JOIN_ID_MAP.get(token, token)
    return {"op": op, "member_openid": member, "stamp": ""}


def parse_join_action(data: str) -> dict | None:
    text = str(data or "").strip()
    if not text.startswith(PREFIX): return None
    try:
        obj = json.loads(_b64d(text[len(PREFIX):]))
    except Exception:
        return None
    if not isinstance(obj, dict): return None
    op = str(obj.get("o") or ""); member = str(obj.get("m") or "").strip(); stamp = str(obj.get("t") or "")
    if op not in (OP_APPROVE, OP_DECLINE) or not member: return None
    return {"op": op, "member_openid": member, "stamp": stamp}


def _group_id(*parts) -> str:
    raw = "|".join(str(p or "") for p in parts).encode("utf-8")
    # QQ button group_id 需要较短的分组 ID（1-16 字符）
    return "g" + hashlib.md5(raw).hexdigest()[:15]


def _button(bid, label, data, *, style=1, visited="", group_id="", permission="admin"):
    return {"id": str(bid)[:64],
            "render_data": {"label": str(label)[:LABEL_MAX], "style": int(style), "visited_label": str(visited)[:LABEL_MAX]},
            "action": {"type": 1, "data": str(data)[:DATA_MAX],
                       "permission": {"type": 2 if permission == "everyone" else 1},
                       "unsupport_tips": "低版本请使用管理员指令处理" if permission != "everyone" else ""},
            **({"group_id": group_id} if group_id else {})}


def build_join_keyboard(requests: list[dict], *, permission: str = "admin", max_requests: int = 3) -> dict | None:
    rows = []; limit = max(1, min(int(max_requests or 1), MAX_ROWS))
    for pos, req in enumerate(list(requests or [])[:limit]):
        member = str(req.get("member_openid") or req.get("openid") or "")
        if not member: continue
        stamp = str(req.get("apply_at") or req.get("updated_at") or "")
        gid = _group_id(member, stamp)
        rows.append({"buttons": [
            _button(encode_join_button_id(OP_APPROVE, member), "通过", encode_join_action(OP_APPROVE, member, stamp), style=1,
                    visited="已通过", group_id=gid, permission=permission),
            _button(encode_join_button_id(OP_DECLINE, member), "拒绝", encode_join_action(OP_DECLINE, member, stamp), style=3,
                    visited="已拒绝", group_id=gid, permission=permission),
        ]})
    if not rows: return None
    return {"content": {"rows": rows}}


def build_appeal_keyboard(verdict_id: int, *, permission: str = "everyone") -> dict:
    """Two inline buttons: AI/second-review and manual admin review."""
    vid = str(int(verdict_id))
    gid = _group_id("appeal", vid)
    btn_ai = _button("qgm2_appeal_ai", "审核机制复核", APPEAL_AI_PREFIX + vid, style=1, visited="已提交",
                     group_id=gid, permission=permission)
    btn_admin = _button("qgm2_appeal_admin", "@管理员复核", APPEAL_ADMIN_PREFIX + vid, style=1, visited="已提交",
                        group_id=gid, permission=permission)
    return {"content": {"rows": [{"buttons": [btn_ai, btn_admin]}]}}
