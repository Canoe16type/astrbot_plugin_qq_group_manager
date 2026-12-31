"""Shared helpers, constants and lightweight formatters used across layers."""
from __future__ import annotations
import ast
import json
import re
from datetime import datetime, timezone
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_NAME = PLUGIN_ROOT.name
PLUGIN_VERSION = '2.0.450'
L_ACTION_CN = {'notice': '仅提醒', 'recall': '撤回消息', 'mute': '禁言', 'recall_mute': '撤回并禁言', 'dismiss': '忽略'}


def _split_id_tokens(text) -> list[str]:
    if isinstance(text, (list, tuple)):
        raw = [str(x).strip() for x in text]
    else:
        raw = re.split(r'[\s,，;；]+', str(text or '').strip())
    out = []
    for x in raw:
        x = str(x or '').strip()
        if x and x not in out:
            out.append(x)
    return out


def _to_rfc3339(value: str) -> str:
    s = str(value or '').strip()
    if not s:
        return ''
    if s.endswith('Z') or re.search(r'[+-]\d\d:\d\d$', s):
        return s
    for fmt in ['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d %H:%M:%S']:
        try:
            dt = datetime.strptime(s, fmt).astimezone()
            return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        except Exception:
            pass
    return s


def _parse_json_loose(raw: str) -> dict:
    """Extract the first JSON object from a model reply (allows code fences/extra text)."""
    text = str(raw or '').strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r'\{.*\}', text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            pass
    return {}


def _format_at(openid: str, username: str = "", markdown: bool = True) -> str:
    """Markdown 用官方最新 @ 标签；非 Markdown 降级为纯昵称文本。"""
    oid = str(openid or "").strip()
    name = str(username or "").strip() or "新成员"
    if markdown and oid:
        return f'<qqbot-at-user id="{oid}" />'
    return name if name.startswith("@") else "@" + name


def _format_verify_info(v) -> str:
    """QQ 入群验证信息可能是 dict（method/answer），转成可读中文。"""
    if isinstance(v, str):
        t = v.strip()
        if t.startswith("{") and "method" in t:
            try:
                v = ast.literal_eval(t)
            except Exception:
                try:
                    v = json.loads(t)
                except Exception:
                    return t
        else:
            return t
    if isinstance(v, dict):
        method = str(v.get("method") or "").strip()
        answer = str(v.get("answer") or v.get("verify_message") or v.get("message") or "").strip()
        if method == "verify_question":
            return "问题验证" + (f"：{answer}" if answer else "")
        if method == "verify_message":
            return "验证消息" + (f"：{answer}" if answer else "")
        if answer:
            return answer
        return "入群验证" if method else ""
    return str(v or "").strip()


def _format_selfcheck(checks: list) -> str:
    ok_n = sum(1 for c in checks if c.get('status') == 'ok')
    lines = [f'QQ官机群管理 自检结果（{ok_n}/{len(checks)} 通过）：']
    for c in checks:
        st = c.get('status')
        mark = 'OK' if st == 'ok' else 'WARN' if st == 'warn' else '错误'
        line = f"[{mark}] {c.get('title')}：{str(c.get('detail') or '')[:120]}"
        if st != 'ok' and c.get('action'):
            line += f"｜建议：{str(c.get('action'))[:80]}"
        lines.append(line)
    return '\n'.join(lines)


def short_openid(value):
    v = str(value or '')
    return v if len(v) <= 10 else '…' + v[-6:]




def extract_group_owner(info) -> str:
    """从 QQ 群信息接口响应中提取群主 openid（兼容多种字段/嵌套结构）。"""
    if not isinstance(info, dict):
        return ""
    for key in ("group_owner", "owner_openid", "owner", "group_owner_openid", "owner_id", "group_owner_id"):
        v = info.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, dict):
            for k2 in ("member_openid", "openid", "user_openid", "id", "user_id"):
                v2 = v.get(k2)
                if isinstance(v2, str) and v2.strip():
                    return v2.strip()
    return ""


def format_operator_markup(event=None, web: bool = False, fallback: str = "管理员") -> str:
    """申诉等操作人展示：网页处理为「网页管理员」，群内成员用 QQ 官方 Markdown @ 标签。"""
    if web:
        return "网页管理员"
    if event is not None:
        uid = ""
        try:
            uid = str(event.get_sender_id() or "")
        except Exception:
            uid = ""
        if not uid:
            try:
                uid = str((getattr(event, "message_obj", None).sender.user_id) or "")
            except Exception:
                uid = ""
        if uid:
            return f'<qqbot-at-user id="{uid}" />'
    return str(fallback or "管理员")


def parse_minutes(raw, default: int = 10):
    """解析禁言时长（字符串/数字）为整数分钟；支持 1分钟/1m/60s/30秒/1小时/1.5h/纯数字。无法解析返回 None。"""
    import math, re as _re
    if raw is None or raw == "": return int(default)
    if isinstance(raw, (int, float)): return int(raw)
    txt = str(raw).strip().lower().replace(" ", "")
    if not txt: return int(default)
    if _re.fullmatch(r"\d+(?:\.\d+)?", txt): return int(float(txt))
    units = {"小时": 60, "钟头": 60, "时": 60, "h": 60, "hr": 60, "小时": 60,
             "分钟": 1, "分": 1, "min": 1, "m": 1,
             "秒钟": 1/60, "秒": 1/60, "s": 1/60, "sec": 1/60,
             "天": 1440, "d": 1440}
    pat = r"(\d+(?:\.\d+)?)(小时|钟头|分钟|秒钟|分|秒|min|sec|hr|h|m|s|d|时|天)"
    total = 0.0; matched = False
    for num, unit in _re.findall(pat, txt):
        total += float(num) * units.get(unit, 1); matched = True
    if not matched: return None
    if _re.sub(pat, "", txt).strip(): return None
    return max(1, int(math.ceil(total)))


def member_display_name(member_row, fallback_openid: str = "") -> str:
    """成员展示名：优先成员档案昵称（username → group_nickname），没有昵称再降级为完整 openid。"""
    row = member_row or {}
    for k in ("username", "group_nickname"):
        v = str(row.get(k) or "").strip()
        if v: return v
    return str(fallback_openid or row.get("openid") or row.get("user_id") or "-")


def parse_rule_add(raw: str, default_minutes: int = 60):
    """解析群规添加文本：名称 | 说明 | 时长（支持全角｜、空格分隔；时长省略默认 60 分钟，支持 10分钟/10m/1小时/纯数字）。
    返回 (content, severity, mute_minutes, name, desc)；无法解析时长返回 None。"""
    import re as _re
    txt = str(raw or "").strip()
    if not txt: return None
    sev_map = {"normal": "normal", "普通": "normal", "中": "normal", "high": "high", "高": "high", "严重": "high",
               "low": "low", "低": "low"}
    name = desc = ""; duration = None; severity = "normal"
    if "|" in txt or "｜" in txt:
        parts = [p.strip() for p in _re.split(r"[|｜]", txt)]
        parts = [p for p in parts if p]
        if not parts: return None
        if len(parts) == 1:
            name = parts[0]
        elif len(parts) == 2:
            d = parse_minutes(parts[1], -1)
            if d is not None and d > 0:
                name = parts[0]; duration = d
            else:
                name = parts[0]; desc = parts[1]
        else:
            name = parts[0]
            if parts[1] in sev_map:
                severity = sev_map[parts[1]]; desc = ""; duration = parse_minutes(parts[2], default_minutes)
                if duration is None: return None
            else:
                desc = parts[1]
                if len(parts) >= 3 and parts[2] in sev_map:
                    severity = sev_map[parts[2]]
                    if len(parts) >= 4:
                        duration = parse_minutes(parts[3], default_minutes)
                        if duration is None: return None
                else:
                    duration = parse_minutes(parts[2], default_minutes)
                    if duration is None: return None
    else:
        tokens = txt.split()
        if len(tokens) >= 2:
            d = parse_minutes(tokens[-1], -1)
            if d is not None and d > 0:
                name = " ".join(tokens[:-1]); duration = d
            else:
                name = txt
        else:
            name = txt
    if duration is None:
        # 省略时长：按文档默认 1 小时
        duration = int(default_minutes)
    if duration <= 0 or duration > 43200: return None
    content = f"{name}：{desc}" if (name and desc and desc != name) else (name or desc)
    return (content, severity, int(duration), name, desc)
