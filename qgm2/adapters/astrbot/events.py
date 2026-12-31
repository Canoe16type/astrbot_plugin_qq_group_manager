"""AstrBot public-event adapter for QGM 2.0."""
from __future__ import annotations

from dataclasses import dataclass, field
from .media import extract_attachments, MediaAttachment

def normalize_media_url(value) -> str:
    """把 QQ 附件 URL 归一化成可访问 http(s) URL；本地路径/未知协议原样返回。"""
    u = str(value or "").strip().strip('<>"\'')
    if not u: return ""
    if u.startswith("//"): return "https:" + u
    if u.startswith(("http://", "https://")): return u
    if "://" not in u and "." in u.split("/")[0]:
        return "https://" + u
    return u


def _raw_quote_attachments(items) -> list[MediaAttachment]:
    out = []
    if not isinstance(items, list): return out
    for att in items:
        if isinstance(att, dict):
            ct = str(att.get("content_type") or att.get("contentType") or "").lower()
            u = normalize_media_url(att.get("url") or att.get("file") or "")
            name = str(att.get("filename") or att.get("name") or "")
        else:
            ct = str(getattr(att, "content_type", "") or "").lower()
            u = normalize_media_url(getattr(att, "url", "") or getattr(att, "file", "") or "")
            name = str(getattr(att, "filename", "") or getattr(att, "name", "") or "")
        if not u: continue
        if ct.startswith("image") or any(name.lower().endswith(x) for x in (".png", ".jpg", ".jpeg", ".gif", ".webp")):
            out.append(MediaAttachment(kind="image", url=u, name=name))
        elif ct.startswith("voice") or ct.startswith("audio") or any(name.lower().endswith(x) for x in (".mp3", ".wav", ".silk", ".amr", ".ogg")):
            out.append(MediaAttachment(kind="voice", url=u, name=name))
        else:
            out.append(MediaAttachment(kind="file", url=u, name=name))
    return out

from ...core.scope import make_scope


@dataclass
class InboundMessage:
    """类 InboundMessage：events 模块的数据/业务对象。"""
    group_id: str
    user_id: str
    username: str
    text: str
    message_id: str = ""
    group_nickname: str = ""
    attachments: list[MediaAttachment] = field(default_factory=list)
    platform_id: str = ""
    raw_group_id: str = ""


def from_event(event) -> InboundMessage | None:
    """Read only public AstrBot event fields; never touch private attrs."""
    try:
        raw_group_id = str(event.get_group_id() or "")
        platform_id = str(event.get_platform_id() or "") if hasattr(event, "get_platform_id") else ""
        group_id = make_scope(platform_id, raw_group_id)
        user_id = str(event.get_sender_id() or "")
        text = str(getattr(event, "message_str", "") or "")
        username = str(event.get_sender_name() or "")
        message_obj = getattr(event, "message_obj", None)
        message_id = str(getattr(message_obj, "message_id", "") or "")
        attachments = extract_attachments(event)
        raw = getattr(message_obj, "raw_message", None)
        author = raw.get("author") if isinstance(raw, dict) else getattr(raw, "author", None)
        raw_username = ""
        member_nickname = ""
        if isinstance(author, dict):
            raw_username = str(author.get("username") or "")
            member_nickname = str(author.get("member_nickname") or "")
        elif author is not None:
            raw_username = str(getattr(author, "username", "") or "")
            member_nickname = str(getattr(author, "member_nickname", "") or "")
        if raw_username.strip():
            username = raw_username.strip()
    except Exception:
        return None
    if not group_id:
        return None
    return InboundMessage(group_id=group_id, user_id=user_id, username=username,
                          text=text, message_id=message_id, group_nickname=member_nickname.strip(),
                          attachments=attachments, platform_id=platform_id, raw_group_id=raw_group_id)


@dataclass
class QuoteInfo:
    """类 QuoteInfo：events 模块的数据/业务对象。"""
    quoted: bool = False
    message_id: str = ""
    text: str = ""
    unsupported: str = ""
    images: list = field(default_factory=list)
    files: list = field(default_factory=list)
    voices: list = field(default_factory=list)
    file_names: dict = field(default_factory=dict)


def extract_quote(event) -> QuoteInfo:
    """Best-effort extraction of the message quoted by a group event.

    Uses only public AstrBot message components first, then the raw payload
    (botpy / dict) as a fallback for QQ official reply events.
    """
    out = QuoteInfo()
    msg_obj = getattr(event, "message_obj", None)
    chain = list(getattr(msg_obj, "message", None) or [])
    Reply = None
    try:
        from astrbot.api.message_components import Reply  # type: ignore
    except Exception:
        Reply = None
    if Reply is not None:
        reply = next((c for c in chain if isinstance(c, Reply)), None)
        if reply is not None:
            out.quoted = True
            rid = getattr(reply, "id", None)
            if rid:
                out.message_id = str(rid)
            parts = []
            for sub in (getattr(reply, "chain", None) or []):
                cname = type(sub).__name__
                if cname in ("Video", "Node"):
                    out.unsupported = cname.lower()
                    continue
                if cname in ("Image", "File", "Record", "Voice", "Audio"):
                    src = normalize_media_url(getattr(sub, "url", "") or getattr(sub, "file", "") or getattr(sub, "path", "") or "")
                    if src:
                        if cname == "Image":
                            out.images.append(src)
                        elif cname in ("Record", "Voice", "Audio"):
                            out.voices.append(src)
                        else:
                            out.files.append(src)
                            _fn = str(getattr(sub, "name", "") or getattr(sub, "file_name", "") or "").strip()
                            if _fn: out.file_names[src] = _fn
                    continue
                t = str(getattr(sub, "text", "") or "").strip()
                if t:
                    parts.append(t)
            if parts:
                out.text = "\n".join(parts)[:4000]
            if not out.text:
                out.text = str(getattr(reply, "message_str", "") or "").strip()[:4000]
    # 同时从 raw_message.msg_elements[0].attachments 补全引用图片/语音/文件（AstrBot Reply.chain 有时缺 URL）
    try:
        _raw = getattr(getattr(event, "message_obj", None), "raw_message", None)
        _els = None
        if isinstance(_raw, dict):
            _els = _raw.get("msg_elements") or _raw.get("message_elements") or _raw.get("elements")
        elif _raw is not None:
            _els = getattr(_raw, "msg_elements", None)
        if isinstance(_els, list) and _els:
            _first = _els[0]
            _atts = _first.get("attachments") if isinstance(_first, dict) else getattr(_first, "attachments", None)
            for _a in _raw_quote_attachments(_atts):
                _tgt = out.images if _a.kind == "image" else (out.voices if _a.kind == "voice" else out.files)
                _u = normalize_media_url(_a.url)
                if _u and _u not in _tgt:
                    _tgt.append(_u)
                    if _a.kind == "file" and getattr(_a, "name", ""):
                        out.file_names[_u] = str(_a.name)
    except Exception:
        pass
    if not out.text:
        try:
            raw = getattr(msg_obj, "raw_message", None)
            if isinstance(raw, dict):
                ref = raw.get("message_reference")
                if isinstance(ref, dict):
                    mid = ref.get("message_id") or ref.get("id")
                    if mid:
                        out.quoted = True
                        out.message_id = out.message_id or str(mid)
                elements = raw.get("msg_elements") or raw.get("message_elements") or raw.get("elements")
                if isinstance(elements, list) and elements:
                    first = elements[0]
                    if isinstance(first, dict):
                        content = str(first.get("content") or "").strip()
                        if content:
                            out.quoted = True
                            out.text = content[:4000]
            else:
                # botpy raw object
                ref = getattr(raw, "message_reference", None) if raw is not None else None
                mid = getattr(ref, "message_id", None) if ref is not None else None
                if mid:
                    out.quoted = True
                    out.message_id = out.message_id or str(mid)
                elements = getattr(raw, "msg_elements", None) if raw is not None else None
                if elements:
                    first = elements[0]
                    content = str(getattr(first, "content", "") or "").strip()
                    if content:
                        out.quoted = True
                        out.text = content[:4000]
        except Exception:
            pass
    if out.quoted and not out.text and not out.message_id:
        out.unsupported = out.unsupported or "unknown"
    return out
