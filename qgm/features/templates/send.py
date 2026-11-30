"""统一消息发送出口。"""

from __future__ import annotations

import re

from astrbot.api.event import MessageChain
from astrbot.api.message_components import Image, Plain

_AT_TAG_RE = re.compile(r'<qqbot-at-user id="([^"]+)"\s*/>')


async def reply(host, event, text) -> None:
    """按模板格式发送 text / markdown / image；失败时尽量降级，不吞消息。"""
    if not text:
        return
    key = getattr(text, "tpl_key", "") or ""
    fmt = host._tpl_format(key) if key else "text"
    content = host._expand_msg_modules(
        str(text), event, fmt, getattr(text, "tpl_target", "")
    )
    if fmt != "markdown" and content:
        group = ""
        try:
            group = str(event.get_group_id() or "") if event is not None else ""
        except Exception:
            group = ""
        content = _AT_TAG_RE.sub(
            lambda m: host._plain_at_name(event, m.group(1), group), content)
    is_img = fmt == "image"
    img_url = ""
    if is_img:
        img_url = str((host._tpl_formats.get(key) or {}).get("url") or "").strip()
    # 图片消息的正文只是配文，允许为空；纯文本 / Markdown 展开后全空就别推空消息
    if not content.strip() and not img_url:
        return
    try:
        if fmt == "markdown":
            try:
                chain = MessageChain([Plain(content)])
                chain.use_markdown(True)
                await event.send(chain)
                return
            except Exception as e:
                # markdown 通道失败（40034124 / 内容校验等）→ 退回纯文本，别把消息吞了
                host.logger.warning(f"markdown 发送失败，降级为纯文本: {e}")
        if is_img:
            if img_url:
                comps: list = [Image(file=img_url)]
                if content.strip():
                    comps.append(Plain("\n" + content.strip()))
                await event.send(MessageChain(comps))
                return
            # 图片地址为空：退回纯文本，绝不吞消息
        chain = MessageChain([Plain(content)])
        chain.use_markdown(False)  # 显式纯文本，避免被平台默认 markdown 解析
        await event.send(chain)
    except Exception as e:
        host.logger.error(f"回复消息失败: {e}")
