"""Permission checks using public AstrBot event/config fields."""
from __future__ import annotations


def get_qq_role(event) -> str:
    try:
        raw = getattr(getattr(event, "message_obj", None), "raw_message", None)
        if isinstance(raw, dict):
            author = raw.get("author") if isinstance(raw.get("author"), dict) else raw.get("author")
        else:
            author = getattr(raw, "author", None)
        if isinstance(author, dict):
            return str(author.get("member_role") or author.get("role") or "")
        if author is not None:
            return str(getattr(author, "member_role", "") or getattr(author, "role", "") or "")
    except Exception:
        pass
    return ""


def is_admin(event, settings: dict, context=None) -> bool:
    sid = str(event.get_sender_id() or "")
    mode = str(settings.get("admin_mode") or "any")
    use_astrbot = bool(settings.get("admin_use_astrbot_admin", True))
    use_qq_role = bool(settings.get("admin_use_qq_role", True))
    extra = settings.get("admin_openids") if isinstance(settings.get("admin_openids"), list) else []
    conds: list[bool] = []
    if use_astrbot:
        c = False
        try:
            if getattr(event, "role", "") == "admin":
                c = True
            admins = []
            if context is not None and hasattr(context, "get_config"):
                cfg = context.get_config() or {}
                admins = cfg.get("admins_id") or []
            if sid in admins:
                c = True
        except Exception:
            pass
        conds.append(c)
    if use_qq_role:
        conds.append(str(get_qq_role(event)) in {"owner", "admin", "1", "2"})
    if extra:
        conds.append(sid in extra)
    if not conds:
        return False
    return all(conds) if mode == "all" else any(conds)
