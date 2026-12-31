"""成员头像/昵称采集 mixin（按实例链式解析，不修改 botpy 全局类）。

AstrBot/botpy 的 GroupMessage 会丢掉 author 里的 username / member_nickname / avatar；
这里不再 monkeypatch 全局 BotWebSocket.on_message，而是由 qq_events.py 在
「已启用本插件的 QQ 官方实例」上链式包裹 state.parsers['group_at_message_create'] 与 ['group_message_create']，
调用原生 parser 前后顺手把原始 author 资料写入成员档案。

未启用本插件的实例：不安装任何 parser 包装，不会执行这里的方法。
"""
from __future__ import annotations

import asyncio
from ...core.scope import make_scope


class ProfileHookMixin:
    """类 ProfileHookMixin：profile_hook_mixin 模块的数据/业务对象。"""
    def _install_botpy_profile_hook(self) -> None:
        """兼容旧调用点：头像采集已合并进 qq_events 的按实例 parser 链式钩子，不再全局改类。"""
        return None

    def _capture_profile_from_raw(self, payload, platform_id: str) -> None:
        """从 group_at_message_create 原始负载的 author 提取头像/昵称并异步更新档案。"""
        try:
            if not isinstance(payload, dict):
                return
            # 兼容直接是事件体 d，或外层 {d: {...}} 两种形态
            d = payload.get("d") if isinstance(payload.get("d"), dict) else payload
            group = str(d.get("group_openid") or d.get("group_id") or "")
            author = d.get("author") if isinstance(d.get("author"), dict) else None
            if not group or not author:
                return
            openid = str(author.get("member_openid") or author.get("id") or "").strip()
            if not openid:
                return
            uname = str(author.get("username") or "").strip()
            nick = str(author.get("member_nickname") or author.get("nickname") or "").strip()
            avatar = str(author.get("avatar") or "").strip()
            # QQ 官方 GroupUser 在群消息里会下发 member_role（owner/admin/member）
            role = str(author.get("member_role") or author.get("role") or "").strip()
            if not (uname or nick or avatar or role):
                return
            pid = str(platform_id or "")
            if getattr(self, "_unloaded", False):
                return
            if not bool(self._settings().get("enable_qq_event_hooks", True)):
                return
            if not pid or not self._is_plugin_allowed_for_platform(pid, f"{pid}:GroupMessage:{group}"):
                return
            gid = make_scope(pid, group)
            # 成员档案开关：关闭后不从群消息采集/更新成员资料
            try:
                cfg = self.store.all_group_settings(gid) if self.store is not None else {}
                if not bool(cfg.get("member_registry_enabled", True)) or not bool(cfg.get("member_record_on_message", True)):
                    return
            except Exception:
                pass
            _spawn = getattr(self, "_spawn_bg", None)
            if callable(_spawn):
                _spawn(self._capture_member_profile(gid, openid, uname, nick, avatar, role))
            elif not getattr(self, "_unloaded", False):
                asyncio.get_running_loop().create_task(self._capture_member_profile(gid, openid, uname, nick, avatar, role))
        except Exception:
            pass

    async def _capture_member_profile(self, gid: str, openid: str, username: str, nick: str, avatar: str, role: str = "") -> None:
        """异步写入成员资料；执行前二次校验卸载标记与实例白名单，避免卸载竞态写入。"""
        try:
            if getattr(self, "_unloaded", False) or self.store is None or not gid or not openid:
                return
            pid, _sep, raw = str(gid).partition("::")
            if pid and raw and not self._is_plugin_allowed_for_platform(pid, f"{pid}:GroupMessage:{raw}"):
                return
            cfg = self.store.all_group_settings(gid)
            if not bool(cfg.get("member_registry_enabled", True)) or not bool(cfg.get("member_record_on_message", True)):
                return
            self.store.update_member_profile(gid, openid, username, nick, avatar, role)
        except Exception:
            pass
