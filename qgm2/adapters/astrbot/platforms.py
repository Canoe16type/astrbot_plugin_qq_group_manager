"""Platform credential adapter (isolated, no private attributes)."""
from __future__ import annotations

from .qq_api import QQOpenAPIClient


def _cfg_get(cfg, key: str) -> str:
    if isinstance(cfg, dict):
        return str(cfg.get(key) or "")
    return str(getattr(cfg, key, "") or "")


def get_qq_client(context, platform_id: str) -> QQOpenAPIClient | None:
    """Resolve QQ official credentials through AstrBot public platform instance."""
    if not platform_id:
        return None
    try:
        platform = context.get_platform_inst(platform_id)
    except Exception:
        platform = None
    if platform is None:
        return None
    cfg = getattr(platform, "config", None)
    appid = _cfg_get(cfg, "appid") or _cfg_get(cfg, "app_id")
    secret = _cfg_get(cfg, "secret") or _cfg_get(cfg, "client_secret")
    if not appid or not secret:
        return None
    return QQOpenAPIClient(appid, secret)
