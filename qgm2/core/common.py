"""Shared helpers, constants and lightweight formatters used across layers."""
from __future__ import annotations
import ast
import json
import re
from datetime import datetime, timezone
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_NAME = PLUGIN_ROOT.name
PLUGIN_VERSION = '2.0.325.1'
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


