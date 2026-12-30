"""统一访问守卫。

所有事件、命令、按钮、raw hook、后台任务都必须调用本模块，禁止在各入口
重复手写白名单判断；之前白名单漏检就是入口分散造成的。"""
from __future__ import annotations

from ..core.common import PLUGIN_NAME


def is_plugin_enabled_for_platform(context, platform_id: str, umo: str = "") -> bool:
    """按 AstrBot 生效配置判断插件是否启用。

    AstrBot 的真实生效配置由 UMO（platform_id:消息类型:会话ID）解析：
    - 优先用调用方传入的真实 umo（例如 event.unified_msg_origin 或群会话）
    - 没有上下文时退回到 pid:GroupMessage:0 的平台级探测（后台任务/安装检查）
    同时尊重 disabled_plugins。
    """
    pid = str(platform_id or "").strip()
    if not pid:
        return False
    if context is None or not hasattr(context, "get_config"):
        return True
    try:
        target_umo = str(umo or "").strip() or f"{pid}:GroupMessage:0"
        try:
            cfg = context.get_config(umo=target_umo)
        except TypeError:
            cfg = context.get_config()
    except Exception:
        return False
    if not cfg:
        return False
    try:
        # 先看禁用名单：即使 plugin_set 里有本插件，disabled_plugins 也拥有更高优先级
        disabled = cfg.get("disabled_plugins") or []
        if PLUGIN_NAME in disabled:
            return False
        # AstrBot 用 plugin_set 表示某个机器人实例的插件白名单；空列表等于一个都不启用
        enabled = cfg.get("plugin_set", ["*"])
        if not isinstance(enabled, (list, tuple, set)):
            return True
        if not enabled:
            return False
        return "*" in enabled or PLUGIN_NAME in enabled
    except Exception:
        return False


def is_qq_official_platform(context, platform_id: str) -> bool:
    """严格限制本插件只能运行在 QQ 官方机器人平台。"""
    pid = str(platform_id or "").strip()
    if not pid:
        return False
    pm = getattr(context, "platform_manager", None) if context is not None else None
    if pm is None or not hasattr(pm, "get_insts"):
        return True
    try:
        insts = pm.get_insts() or []
    except Exception:
        return False
    for p in insts:
        try:
            meta = p.meta()
            if str(getattr(meta, "id", "")) != pid:
                continue
        except Exception:
            continue
        # 同时看平台元数据名称和适配器类名，兼容 qq_official 与 qq_official_webhook
        mname = str(getattr(p.meta(), "name", "") or "").lower()
        mod = type(p).__module__.lower()
        cname = type(p).__name__.lower()
        return mname in ("qq_official", "qq_official_webhook", "qqofficial") or "qqofficial" in mod or "qqofficial" in cname
    return False


def is_plugin_allowed_for_platform(context, platform_id: str, umo: str = "") -> bool:
    """所有业务入口的统一准入判断（支持传入真实会话 umo 解析 AstrBot 配置档案）。"""
    return is_plugin_enabled_for_platform(context, platform_id, umo) and is_qq_official_platform(context, platform_id)


def platform_by_bot_client(context, bot_client):
    """通过 client 对象精确匹配平台实例，匹配不到时返回 None。"""
    try:
        insts = context.platform_manager.get_insts() if context is not None else []
        if bot_client is not None:
            for p in insts:
                if getattr(p, "client", None) is bot_client:
                    return p
    except Exception:
        pass
    return None
