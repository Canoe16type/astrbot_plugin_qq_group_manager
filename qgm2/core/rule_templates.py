"""Built-in group rule templates (append-only, migrated from 1.20)."""
from __future__ import annotations

TEMPLATES = {
    "基础": {
        "desc": "广告、辱骂、刷屏三类基础群规，适合大多数群。",
        "rules": [
            ("广告/拉人", "发布广告、拉人、推广链接或二维码", 600),
            ("辱骂/人身攻击", "辱骂、人身攻击、恶意挑衅", 600),
            ("刷屏/重复", "连续刷屏、重复发送相同内容", 300),
        ],
    },
    "严格广告": {
        "desc": "在基础群规上加强引流、私加好友和二维码治理。",
        "rules": [
            ("广告/拉人", "发布广告、拉人、推广链接或二维码", 1800),
            ("引流/二维码", "发布引流二维码、群号或站外联系方式", 1800),
            ("私加好友", "未经允许批量私加好友、推销", 900),
            ("辱骂/人身攻击", "辱骂、人身攻击、恶意挑衅", 900),
            ("刷屏/重复", "连续刷屏、重复发送相同内容", 600),
        ],
    },
    "宽松闲聊": {
        "desc": "只保留明显恶性和刷屏规则，适合闲聊群。",
        "rules": [
            ("人身攻击", "辱骂、人身攻击、恶意挑衅", 300),
            ("恶意刷屏", "连续刷屏、重复发送相同内容", 180),
        ],
    },
}


def render_list() -> str:
    lines = ["群规模板（追加，不覆盖现有群规）："]
    for name, t in TEMPLATES.items():
        lines.append(f"· {name}：{t['desc']}")
    lines.append("用法：/群管 群规 模板 <名称>         查看预览")
    lines.append("      /群管 群规 模板 <名称> 应用    追加到本群")
    return "\n".join(lines)


def render_preview(name: str, current: int) -> str:
    t = TEMPLATES.get(name)
    if not t:
        return f"没有模板「{name}」。可用：{' / '.join(TEMPLATES)}"
    lines = [f"模板「{name}」：{t['desc']}", f"当前群规 {current} 条，应用后追加 {len(t['rules'])} 条："]
    for i, (rname, content, sec) in enumerate(t["rules"], 1):
        lines.append(f"{i}. {rname}：{content}｜禁言 {max(1, sec // 60)} 分钟")
    lines.append(f"确认追加：/群管 群规 模板 {name} 应用")
    return "\n".join(lines)


def rules_for(name: str) -> list[dict]:
    t = TEMPLATES.get(name)
    if not t:
        return []
    return [{"name": n, "content": c, "severity": "normal", "mute_minutes": max(1, int(sec // 60))} for n, c, sec in t["rules"]]


def list_templates() -> list[dict]:
    out = []
    for name, t in TEMPLATES.items():
        out.append({"name": name, "desc": t["desc"], "rules": rules_for(name)})
    return out
