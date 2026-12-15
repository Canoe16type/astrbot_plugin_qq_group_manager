def has_report_content(rep: dict) -> bool:
    return bool((rep.get("text") or "").strip() or rep.get("images") or rep.get("files") or rep.get("voices"))


def cache_signature(images=None, context=None) -> str:
    import hashlib
    from .media import image_key
    parts = [image_key(x) for x in (images or [])] + ["ctx:" + str(x) for x in (context or [])]
    return hashlib.sha1("\0".join(sorted(parts)).encode()).hexdigest()[:12]
