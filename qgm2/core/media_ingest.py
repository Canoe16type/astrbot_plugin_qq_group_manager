"""Combine media attachments into moderation text (initial file-text stage)."""
from __future__ import annotations
from .media_parser import extract_file_text


async def collect_media_text(attachments, *, enable_file_text: bool = False,
                             file_max_mb: int = 5, downloader=None,
                             enable_voice_text: bool = False, stt_fn=None,
                             voice_max_seconds: int = 60, on_event=None) -> str:
    if not attachments:
        return ""
    parts = []
    def _emit(status, kind, detail=""):
        if on_event is not None:
            try: on_event(status, kind, detail)
            except Exception: pass
    if enable_voice_text:
        for att in attachments:
            if getattr(att, "kind", "") == "voice":
                try:
                    dur = float(getattr(att, "duration", 0) or 0)
                except Exception:
                    dur = 0.0
                if voice_max_seconds and dur > float(voice_max_seconds):
                    _emit("skip", "voice", f"duration={dur:g}s > {voice_max_seconds}s")
                    continue
                asr = str(getattr(att, "asr_text", "") or "").strip()
                if asr:
                    _emit("ok", "voice", f"source=asr chars={len(asr)}")
                elif stt_fn is not None and getattr(att, "url", ""):
                    try:
                        asr = str(await stt_fn(str(att.url)) or "").strip()
                        _emit("ok" if asr else "empty", "voice", f"source=stt chars={len(asr)}")
                    except Exception as exc:
                        _emit("failed", "voice", f"stt error={type(exc).__name__}: {str(exc)[:100]}")
                        asr = ""
                else:
                    _emit("skip", "voice", "no_asr_and_no_stt")
                if asr.strip().startswith(("<coroutine object", "coroutine object")):
                    _emit("failed", "voice", "stt_returned_coroutine_repr")
                    asr = ""
                if asr: parts.append(asr[:20000])
    if not enable_file_text or downloader is None:
        return ("\n".join(parts))[:20000]
    max_bytes = max(1, int(file_max_mb)) * 1024 * 1024
    for att in attachments:
        if getattr(att, "kind", "") != "file":
            continue
        url = str(getattr(att, "url", "") or "")
        name = str(getattr(att, "name", "") or "")
        if not url:
            _emit("failed", "file", f"no_url name={name}")
            continue
        try:
            data, _mime = await downloader(url, max_bytes=max_bytes)
            text = extract_file_text(name or "file.txt", data, max_bytes=max_bytes)
            if text:
                parts.append(text); _emit("ok", "file", f"name={name} chars={len(text)}")
            else:
                _emit("empty", "file", f"name={name} no_text")
        except Exception as exc:
            _emit("failed", "file", f"name={name} error={type(exc).__name__}: {str(exc)[:100]}")
            continue
        if sum(len(x) for x in parts) >= 20000:
            break
    return ("\n".join(parts))[:20000]
