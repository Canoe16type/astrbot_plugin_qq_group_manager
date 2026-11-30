"""管理员权限判断。

依赖 host 的配置读取、AstrBot context 和 QQ 角色解析；只集中判断，不改变规则。
"""

from __future__ import annotations


def get_qq_role(event):
    """尝试从事件 raw_message.author 读取 QQ 群角色；官方通道通常为 None。"""
    try:
        raw = event.message_obj.raw_message
        author = getattr(raw, "author", None)
        if author is None:
            return None
        return getattr(author, "member_role", None) or getattr(author, "role", None)
    except Exception:
        return None


def is_bot_admin_only(host, event) -> bool:
    sid = event.get_sender_id()
    try:
        if bool(host._read_config_value(("admin", "admin_use_astrbot_admin"), default=True,
                                        legacy_keys=("admin_use_astrbot_admin",))):
            admins = (host.context.get_config() or {}).get("admins_id") or []
            if sid in admins or getattr(event, "role", "") == "admin":
                return True
    except Exception as e:
        host.logger.debug(f"[权限] 读取 AstrBot 管理员列表失败，回退到插件配置：{e}")
    extra = host._read_config_value(("admin", "admin_openids"), default=[],
                                    legacy_keys=("admin_openids",)) or []
    return sid in extra


def is_admin(host, event) -> bool:
    conds: list[bool] = []
    sender_id = event.get_sender_id()
    if bool(host._read_config_value(("admin", "admin_use_astrbot_admin"), default=True,
                                    legacy_keys=("admin_use_astrbot_admin",))):
        c = getattr(event, "role", "") == "admin"
        try:
            admins = (host.context.get_config() or {}).get("admins_id") or []
            if sender_id in admins:
                c = True
        except Exception as e:
            host.logger.debug(f"[权限] 读取 AstrBot admins_id 失败，回退到事件角色：{e}")
        conds.append(c)
    if bool(host._read_config_value(("admin", "admin_use_qq_role"), default=True,
                                    legacy_keys=("admin_use_qq_role",))):
        role = host._get_qq_role(event)
        host.logger.debug(f"QQ 群角色判定: sender={sender_id} role={role}")
        conds.append(str(role) in ("owner", "admin", "1", "2"))
    extra = host._read_config_value(("admin", "admin_openids"), default=[],
                                    legacy_keys=("admin_openids",)) or []
    if extra:
        conds.append(sender_id in extra)
    if not conds:
        host.logger.warning("管理员判定条件全部关闭，所有群管指令将被拒绝！")
        return False
    mode = str(host._read_config_value(("admin", "admin_mode"), default="any",
                                       legacy_keys=("admin_mode",)))
    result = all(conds) if mode == "all" else any(conds)
    host.logger.debug(f"管理员判定结果: {result} (mode={mode} sender={sender_id})")
    return result


def is_qq_admin_openid(host, group: str, member: str) -> bool:
    try:
        return member in (getattr(host, "_qq_group_admins", None) or {}).get(group, set())
    except Exception:
        return False
