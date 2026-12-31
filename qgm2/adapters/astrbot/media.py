"""Extract public media components from AstrBot events."""
from __future__ import annotations

from dataclasses import dataclass

def _abs_media_url(value) -> str:
    u = str(value or "").strip().strip('<>"\'')
    if not u: return ""
    if u.startswith("//"): return "https:" + u
    if u.startswith(("http://", "https://")): return u
    if "://" not in u and "." in u.split("/")[0]: return "https://" + u
    return u


def _raw_attachments(msg_obj) -> list:
    raw = getattr(msg_obj, "raw_message", None)
    els = None
    if isinstance(raw, dict):
        els = raw.get("msg_elements") or raw.get("message_elements") or raw.get("elements")
    elif raw is not None:
        els = getattr(raw, "msg_elements", None)
    if not isinstance(els, list): return []
    out = []
    for el in els:
        atts = el.get("attachments") if isinstance(el, dict) else getattr(el, "attachments", None)
        if isinstance(atts, list): out.extend(atts)
    return out



def _float_duration(comp) -> float:
    for attr in ("duration", "length", "duration_ms"):
        raw = getattr(comp, attr, None)
        if raw is None:
            continue
        try:
            val = float(raw)
        except Exception:
            continue
        if attr == "duration_ms" or val > 600:
            val = val / 1000.0
        return max(0.0, val)
    return 0.0


@dataclass
class MediaAttachment:
    """类 MediaAttachment：media 模块的数据/业务对象。"""
    kind: str
    url: str = ""
    path: str = ""
    name: str = ""
    asr_text: str = ""
    duration: float = 0.0


def extract_attachments(event) -> list[MediaAttachment]:
    out: list[MediaAttachment] = []
    try:
        msg_obj = getattr(event, "message_obj", None)
        components = getattr(msg_obj, "message", None) or []
        # 先收集 Reply.chain 里被引用消息的媒体 URL，避免把引用内容（图片/语音/文件）当成当前举报/命令消息自身附件缓存
        _has_reply = False
        _quoted_srcs = set()
        def _src_of(c):
            try:
                return _abs_media_url(getattr(c, "url", "") or getattr(c, "file", "") or getattr(c, "path", "") or "")
            except Exception:
                return ""
        for c in components:
            t = getattr(c, "type", None); tname = str(getattr(t, "name", t) or "").lower()
            if "reply" in tname:
                _has_reply = True
                for q in (getattr(c, "chain", None) or []):
                    u = _src_of(q)
                    if u: _quoted_srcs.add(u)
        for comp in components:
            t = getattr(comp, "type", None)
            tname = str(getattr(t, "name", t) or "").lower()
            if "reply" in tname or "text" in tname or "plain" in tname or "at" in tname:
                continue
            _cu = _src_of(comp)
            if _cu and _cu in _quoted_srcs:
                continue  # 顶层展开的被引用附件，不属于当前消息
            if "image" in tname:
                out.append(MediaAttachment(
                    kind="image", url=_abs_media_url(getattr(comp, "url", "") or getattr(comp, "file", "") or ""),
                    path=str(getattr(comp, "path", "") or ""), name=""))
            elif "record" in tname or "voice" in tname:
                out.append(MediaAttachment(
                    kind="voice", url=_abs_media_url(getattr(comp, "url", "") or getattr(comp, "file", "") or ""),
                    path=str(getattr(comp, "path", "") or ""), name="",
                    asr_text=str(getattr(comp, "asr_refer_text", "") or getattr(comp, "text", "") or ""),
                    duration=_float_duration(comp)))
            elif "file" in tname:
                out.append(MediaAttachment(
                    kind="file", url=_abs_media_url(getattr(comp, "url", "") or ""),
                    path=str(getattr(comp, "file_", "") or getattr(comp, "path", "") or ""),
                    name=str(getattr(comp, "name", "") or "")))
        # AstrBot QQ 官方适配器不构造 File 组件且附件可能缺失：从 raw_message.msg_elements.attachments 补齐；
        # 带 Reply 引用时 raw attachments 可能是被引用消息附件：跳过与引用 URL 重叠的、以及无 URL 的条目
        _seen = {(a.kind, a.url) for a in out if a.url}
        for att in _raw_attachments(msg_obj):
            try:
                if isinstance(att, dict):
                    ct = str(att.get("content_type") or att.get("contentType") or "").lower()
                    u = _abs_media_url(att.get("url") or att.get("file") or "")
                    name = str(att.get("filename") or att.get("name") or "")
                    asr = str(att.get("asr_refer_text") or att.get("asr_text") or "")
                    dur = float(att.get("duration") or 0) or 0.0
                else:
                    ct = str(getattr(att, "content_type", "") or "").lower()
                    u = _abs_media_url(getattr(att, "url", "") or getattr(att, "file", "") or "")
                    name = str(getattr(att, "filename", "") or getattr(att, "name", "") or "")
                    asr = str(getattr(att, "asr_refer_text", "") or getattr(att, "asr_text", "") or "")
                    dur = float(getattr(att, "duration", 0) or 0) or 0.0
                if not u: continue
                if _has_reply and u in _quoted_srcs: continue
                low = name.lower()
                if ct.startswith("image") or low.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
                    kind = "image"; asr = ""; dur = 0.0
                elif ct.startswith(("voice", "audio")) or low.endswith((".mp3", ".wav", ".ogg", ".amr", ".silk", ".m4a")):
                    kind = "voice"
                else:
                    kind = "file"; asr = ""; dur = 0.0
                if (kind, u) in _seen: continue
                _seen.add((kind, u))
                out.append(MediaAttachment(kind=kind, url=u, name=name, asr_text=asr, duration=dur))
            except Exception:
                continue
    except Exception:
        return out
    return out
