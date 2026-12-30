"""Composite bot+group scope keys."""
SEP = "::"


def make_scope(platform_id: str, group_id: str) -> str:
    gid = str(group_id or "")
    pid = str(platform_id or "")
    if not pid or SEP in gid:
        return gid
    return f"{pid}{SEP}{gid}"


def split_scope(scope: str) -> tuple[str, str]:
    text = str(scope or "")
    if SEP in text:
        pid, raw = text.split(SEP, 1)
        return pid, raw
    return "", text
