from . import attachments


async def enrich_media(host, rep, event, settings, g):
    if rep.get("files") and settings.get("enable_file_text"):
        _fm = await attachments.extract_files(host, rep["files"], settings.get("file_max_mb", 5), 20, g)
        rep["media"] = _fm
        _ft = "\n".join(f"[文件 {x.get('name','')}] {x.get('text')}" for x in _fm if x.get("text"))
        if _ft: rep["text"] = ((rep.get("text") or "") + ("\n" if rep.get("text") else "") + _ft)
    if rep.get("files") or rep.get("voices"):
        try:
            host.logger.info(f"{host._ctx('', g, '')}[审核][媒体] files={len(rep.get('files') or [])} voices={len(rep.get('voices') or [])} file_text={bool(settings.get('enable_file_text'))} voice_text={bool(settings.get('enable_voice_text'))}")
        except Exception:  # noqa: BLE001  # silent-cleanup
            pass
    if rep.get("voices") and settings.get("enable_voice_text"):
        _vm = await attachments.extract_voices(host, rep["voices"], event, settings.get("voice_max_seconds", 60), g)
        rep.setdefault("media", []).extend(_vm)
        _vt = "\n".join(x.get("text") for x in _vm if x.get("text"))
        if _vt: rep["text"] = ((rep.get("text") or "") + ("\n" if rep.get("text") else "") + _vt)
    return rep
