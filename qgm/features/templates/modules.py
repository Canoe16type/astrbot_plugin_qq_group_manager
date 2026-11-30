"""模板内置模块展开：{at}、{avatar}、旧 <@openid> 标签。"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from astrbot.api.event import AstrMessageEvent

AVATAR_URL_FMT = "https://q.qlogo.cn/qqapp/{appid}/{openid}/{size}"
AVATAR_SRC_TIERS = (40, 100, 640)
_AVATAR_PH_RE = re.compile(r"\{avatar(?::(\d+))?\}")
_LEGACY_AT_RE = re.compile(r"<@!?([0-9A-Za-z_-]{8,})>")


def expand_msg_modules(host, text: str, event: "AstrMessageEvent | None", fmt: str,
                       target: str = "", platform_id: str = "") -> str:
    """展开模板里的内置模块。

    ``{at}``         → @成员 标签（_render 传了 at= 时不会残留到这里）
    ``{avatar}``     → 成员头像，走 markdown 图片语法，仅 markdown 格式生效
    ``{avatar:160}`` → 指定展示尺寸（夹在 24~320px，自动选清晰度档位）
    旧 ``<@openid>`` → 自动升级为官方新标签。

    ``event`` 可以为 None：入群欢迎这类没有可回复事件、只能发主动消息的
    场景拿不到事件，此时用 ``platform_id`` + ``target``（成员 openid）拼标签。
    """
    if not text:
        return text
    need_at = "{at}" in text
    need_avatar = "{avatar" in text
    need_legacy = "<@" in text
    if not (need_at or need_avatar or need_legacy):
        return text

    if event is not None:
        try:
            pid = event.get_platform_id()
        except Exception:
            pid = ""
    else:
        pid = platform_id
    appid = host._platform_appid(pid) if pid else ""
    if target:
        openid = str(target).strip()
    else:
        try:
            openid = str(event.get_sender_id() or "").strip() if event is not None else ""
        except Exception:
            openid = ""

    if need_at:
        tag = host._at_tag(openid) if (appid and openid) else ""
        if not tag:  # 非 QQ 官方通道或拿不到 openid：退化成文字 @昵称
            try:
                nick = str(event.get_sender_name() or "").strip() if event is not None else ""
            except Exception:
                nick = ""
            tag = f"@{nick}" if nick else ""
        text = text.replace("{at}", tag)

    if need_avatar:
        def _sub(m):
            # 纯文本 / 图片消息里塞不进 markdown 图片，静默去掉避免露出语法
            if not openid or fmt != "markdown":
                return ""
            try:
                disp = int(m.group(1)) if m.group(1) else 100
            except ValueError:
                disp = 100
            disp = max(24, min(disp, 320))
            # 官方事件优先提供头像 URL；旧适配器没有该字段时回退 qlogo 拼接
            url = host._official_avatar_url(event, openid)
            if not url:
                if not appid:
                    return ""
                # 小图档只取小源，别为一个表情大小的头像拉 640 大图
                src = next((t for t in AVATAR_SRC_TIERS if t >= disp), AVATAR_SRC_TIERS[-1])
                url = AVATAR_URL_FMT.format(appid=appid, openid=openid, size=src)
            return f"![avatar #{disp}px #{disp}px]({url})"

        text = _AVATAR_PH_RE.sub(_sub, text)

    if need_legacy and appid:
        # 只升级 QQ 官方通道；频道/其他平台的 <@id> 不是 openid，不能动
        text = _LEGACY_AT_RE.sub(lambda m: host._at_tag(m.group(1)), text)
    return text
