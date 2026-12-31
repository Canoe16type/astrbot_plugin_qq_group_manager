"""Template defaults and validation for QGM 2.0."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

BASE = Path(__file__).resolve().parent
DEFAULT_TEMPLATES = json.loads((BASE / "template_defaults.json").read_text(encoding="utf-8"))
DEFAULT_FORMATS = json.loads((BASE / "template_formats_default.json").read_text(encoding="utf-8"))
ALLOWED_TYPES = {"text", "markdown", "image"}
ALLOWED_IMAGE_SOURCES = {"url", "local", "html"}
VAR_LABELS = {
    "user": "成员", "avatar": "头像", "username": "成员昵称", "group": "群名", "rule": "规则",
    "duration": "时长", "duration_text": "时长文本", "action": "动作", "reason": "原因",
    "reason_line": "原因行", "count": "次数", "days": "天数", "error": "错误信息",
    "list": "列表", "max": "最大数量", "names": "成员列表", "id": "编号",
    "bot_name": "机器人昵称", "short": "简短信息", "extra": "附加信息", "strategy": "策略",
    "date": "日期", "time": "时间", "muted_count": "禁言人数", "pending_count": "待审数量",
    "basis_detail": "判定依据", "category": "类别", "category_public": "公开类别",
    "method": "方式", "at": "@成员", "at_admins": "提醒管理员", "next": "下次处理", "severity": "严重度",
    "severity_label": "严重度标签", "verdict": "判定结果", "admins": "管理员列表",
    "operator": "操作人", "punish": "处罚内容", "unmute": "解除禁言", "vid": "判定编号",
    "record_id": "记录编号", "mentions": "提醒对象", "join_count": "入群次数",
    "leave_count": "退群次数", "leave_today": "今日退群", "coverage": "覆盖范围",
    "detail": "详情", "summary": "摘要", "table": "表格",
}
VAR_ALIASES = {"机器人名称": "bot_name", "机器人": "bot_name"}
VAR_HINTS = {
    "user": "成员称呼/展示名：优先成员昵称，缺失时回退 openid 尾号；纯文本，不会触发 @ 提醒",
    "username": "成员昵称：成员 QQ 昵称（缺失时回退 openid 尾号）；纯文本，不会触发 @ 提醒",
    "at": "真正 @ 成员：按 QQ 群消息语法生成 @ 提及，会提醒对方",
    "bot_name": "当前机器人昵称：通过 QQ GET /users/@me 自动获取，多机器人实例按实例区分并缓存",
    "avatar": "成员头像 URL",
    "group": "当前群名（取本群别名/群信息名）",
    "rule": "命中的规则/违规摘要",
    "reason": "判定原因或处理原因",
    "duration": "时长文本（例如 10 分钟 / 未禁言）",
    "duration_text": "时长后缀（例如 （10 分钟））",
    "action": "动作标识或中文动作",
    "count": "次数/数量",
    "range": "时间范围",
    "list": "列表正文",
    "error": "错误信息",
    "operator": "操作人/管理员",
    "record_id": "记录编号（判定/处罚/申诉 ID）",
}
CN_TO_VAR = {v: k for k, v in VAR_LABELS.items()}
CN_TO_VAR.update(VAR_ALIASES)
# 模板里直接使用、无需英文 key 的中文变量（发送代码直接传中文 key）
CN_ALIAS_ONLY = {"记录ID", "初步结论", "管理员", "结果", "群名"}
ALLOWED_VARIABLES = ["{" + v + "}" for v in VAR_LABELS.values()] + ["{" + k + "}" for k in VAR_ALIASES]

CATEGORY_ORDER = ["通用", "禁言", "撤回", "审批", "成员事件", "机器人入群", "审核", "记录查询", "申诉", "定时汇报", "其他"]
_NAME_OVERRIDES = {
    "mod_hit_semantic": ("审核", "语义判定回执"),
    "mod_dry_run_semantic": ("审核", "语义试运行回执"),
    "msg_records_table": ("记录查询", "记录列表"),
    "msg_records_empty": ("记录查询", "记录为空"),
    "msg_records_detail": ("记录查询", "记录详情"),
    "msg_records_summary": ("记录查询", "记录汇总"),
    "msg_records_not_found": ("记录查询", "记录不存在"),
    "msg_records_need_mine": ("记录查询", "仅限本人查询"),
    "msg_records_detail_denied": ("记录查询", "无权查看详情"),
    "msg_records_summary_denied": ("记录查询", "无权查看汇总"),
    "msg_records_cooldown": ("记录查询", "查询冷却中"),
    "msg_welcome_rejoin": ("成员事件", "入群欢迎（含次数）"),
    "msg_member_leave_rejoin": ("成员事件", "退群再入群通知（含次数）"),
    "msg_unsupported_msg_type": ("审核", "不支持的消息类型"),
    "msg_quote_image_lost": ("审核", "引用图片失效"),
    "msg_report_daily": ("定时汇报", "定时汇报正文"),
}


@lru_cache(maxsize=256)
def template_meta(key: str) -> dict:
    raw = DEFAULT_TEMPLATES.get(key) or {}
    desc = str(raw.get("description") or "")
    if key in _NAME_OVERRIDES:
        category, name = _NAME_OVERRIDES[key]
    elif " · " in desc:
        category, name = desc.split(" · ", 1)
    else:
        category = "其他"
        name = desc.replace("（Markdown）", "").strip() or key
    name = name.replace("（Markdown）", "").strip()
    category = category.strip() or "其他"
    text = str(raw.get("default") or "") + " " + str(raw.get("hint") or "")
    vars_cn = []
    for m in re.finditer(r"\{([^{}\s]+)\}", text):
        raw_name = m.group(1)
        label = raw_name if (raw_name in CN_TO_VAR or raw_name in CN_ALIAS_ONLY) else VAR_LABELS.get(raw_name)
        if label and label not in vars_cn:
            vars_cn.append(label)
    return {"category": category, "name": name, "description": desc, "hint": str(raw.get("hint") or ""),
            "variables": vars_cn, "variables_en": [CN_TO_VAR.get(v, v) for v in vars_cn]}


def convert_placeholders_to_cn(text: str) -> str:
    return re.sub(r"\{([a-zA-Z_][\w]*)\}", lambda m: "{" + VAR_LABELS.get(m.group(1), m.group(1)) + "}", str(text or ""))


def default_content(key: str) -> str:
    meta = DEFAULT_TEMPLATES.get(key) or {}
    return str(meta.get("default") or "")


def default_format(key: str) -> dict:
    meta = DEFAULT_FORMATS.get(key) or {}
    kind = str(meta.get("type") or "markdown").lower()
    if kind not in ALLOWED_TYPES:
        kind = "text"
    return {
        "type": kind,
        "image": {
            "source": "url",
            "url": str(meta.get("url") or ""),
            "path": "",
            "html": "",
            "width": int(meta.get("width") or 0),
            "height": int(meta.get("height") or 0),
        },
    }


def validate_template_fields(kind: str, content: str, image: dict | None = None) -> dict:
    if kind not in ALLOWED_TYPES:
        raise ValueError("模板类型无效")
    if not isinstance(content, str) or len(content) > 20000:
        raise ValueError("模板内容无效或过长")
    image = image or {}
    source = str(image.get("source") or "url")
    if source not in ALLOWED_IMAGE_SOURCES:
        raise ValueError("图片来源类型无效")
    out_image = {
        "source": source,
        "url": str(image.get("url") or "")[:1000],
        "path": str(image.get("path") or "")[:300],
        "html": str(image.get("html") or "")[:20000],
        "width": max(0, min(int(image.get("width") or 0), 4096)),
        "height": max(0, min(int(image.get("height") or 0), 4096)),
    }
    if kind == "image":
        if source == "url" and not out_image["url"]:
            raise ValueError("图片链接不能为空")
        if source == "local" and not out_image["path"]:
            raise ValueError("本地图片路径不能为空")
        if source == "html" and not out_image["html"]:
            raise ValueError("HTML 内容不能为空")
    return {"type": kind, "content": content, "image": out_image}


def expand_message_modules(content: str, variables: dict, markdown: bool = False) -> str:
    """展开旧版内置消息模块：{avatar}/{头像}（可带 :尺寸）与 {at}/{@成员}。

    - Markdown：{avatar:N} -> ![avatar #Npx #Npx](头像URL)
    - 纯文本：{avatar} 自动移除（不再输出裸 URL）
    - {at} / {@成员} 已由变量表替换为 <qqbot-at-user .../>（Markdown）或 @昵称（文本）
    """
    import re as _re
    text = str(content or "")
    if not text: return text
    v = variables or {}
    avatar_url = str(v.get("avatar") or v.get("头像") or v.get("avatar_url") or "").strip()
    if not avatar_url.startswith(("http://", "https://")):
        avatar_url = ""
    def _av(m):
        if not markdown or not avatar_url:
            return ""
        try: n = int(m.group(1) or 100)
        except Exception: n = 100
        n = max(24, min(500, n))
        return f"![avatar #{n}px #{n}px]({avatar_url})"
    text = _re.sub(r"\{(?:avatar|头像)(?::(\d+))?\}", _av, text)
    return text


def render_variables(content: str, variables: dict) -> str:
    """Replace both legacy English placeholders and Chinese display placeholders.

    Any known variable left without a supplied value is replaced with empty
    string instead of leaking a literal ``{变量}`` placeholder into chat.
    """
    text = str(content or "")
    for key, value in (variables or {}).items():
        k = str(key).lstrip("{").rstrip("}")
        val = str(value if value is not None else "")
        text = text.replace("{" + k + "}", val)
        cn = VAR_LABELS.get(k)
        if cn:
            text = text.replace("{" + cn + "}", val)

    def _clean(m):
        name = m.group(1)
        if name in VAR_LABELS or name in CN_TO_VAR:
            return ""
        return m.group(0)
    return re.sub(r"\{([@A-Za-z0-9_\u4e00-\u9fff]+)\}", _clean, text)
