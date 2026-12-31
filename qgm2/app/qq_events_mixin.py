# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'main.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 2026-12-25 05:30:34 UTC (1798176634)

"""QQ 原始事件与审批辅助 mixin。

负责成员进退群/入群申请/机器人上下线等事件处理、成员解析、入群审批目标
与 join_request_id 补查、操作日志和状态摘要。
所有事件进入业务前都必须先通过平台白名单 + QQ 官方平台校验。"""
from __future__ import annotations
from ..core.timeutil import now_iso, timezone_name
import asyncio
import ast
import base64
import functools
import json
import hashlib
import queue
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import Image, Plain
from astrbot.api.event.filter import EventMessageType
from astrbot.api.star import Context, Star, StarTools
from astrbot.api.web import json_response, request, stream_response, file_response
from ..core.selfcheck import run_selfcheck, run_repair
from ..core.observability import LogBuffer, format_log_line
from ..core.day_log import DailyFileLogger
from ..core.evidence import EvidenceService
from ..core.appeals import AppealService
from ..core.penalties import PenaltyService
from ..core.storage import SQLiteStore, StorageUnavailable
from ..adapters.web.routes import register_routes
from ..adapters.astrbot.events import from_event, extract_quote
from ..adapters.astrbot.platforms import get_qq_client
from ..adapters.astrbot.qq_api import QQAPIError
from ..core.pipeline import ModerationPipeline
from ..core.members import MemberService
from ..core.lexicon import LexiconService, seed_builtin_lexicons, lexicon_item_count, parse_lexicon_document, canonical_lexicon_json
from ..core.rules import RulesService
from ..core.settings import validate_group_settings, validate_global_settings, GROUP_DEFAULTS
from ..core.permissions import is_admin as permission_is_admin
from ..core.stats import StatsService
from ..core.rate_limit import MessageRateLimiter
from ..core.buttons import build_join_keyboard, build_appeal_keyboard, parse_join_action, OP_APPROVE, APPEAL_PREFIX, APPEAL_AI_PREFIX, APPEAL_ADMIN_PREFIX
from ..core.scope import make_scope, split_scope
from ..adapters.astrbot.qq_events import install_qq_event_support
from ..core.dedup import DedupCache
from ..core.concurrency import AsyncGate
from ..core.media_ingest import collect_media_text
from ..core.media_download import download_media
from ..core.vision import build_vision_prompt, normalize_vision_result
from ..core.netguard import is_safe_url_async
from ..core.backup import backup_sqlite, list_backups, restore_sqlite, prune_backups, delete_backup, import_backup, backup_file_path, MAX_IMPORT_BYTES
from ..core.moderation import ModerationEngine, normalize_text
from ..core.templates import DEFAULT_TEMPLATES, render_variables, validate_template_fields, VAR_LABELS, CATEGORY_ORDER
from ..core import rule_templates
from ..core import categories
from ..core.penalty import plan_penalty, severity_seconds
from ..core.common import (
    extract_group_owner,
    PLUGIN_NAME, PLUGIN_VERSION, L_ACTION_CN, _split_id_tokens, _to_rfc3339,
    _parse_json_loose, _format_at, _format_verify_info, _format_selfcheck,
    short_openid,
)
from ..interfaces.astrbot.web_handlers import WebAPIHandlers
from ..app.tasks import BackgroundTasks
from ..app.guards import (
    is_plugin_enabled_for_platform, is_qq_official_platform,
    is_plugin_allowed_for_platform, platform_by_bot_client,
)
from ..adapters.astrbot.profile_hook_mixin import ProfileHookMixin
from ..interfaces.astrbot.command_impls import CommandImpls
def _traced_command(label: str):
    def deco(fn):
        @functools.wraps(fn)
        async def wrapper(self, event, *args, **kwargs):
            bot = group = '-'; sender = ''
            try:
                gid = self._event_gid(event); bot, group = self._scope_parts(gid)
                sender = str(event.get_sender_id() or '')[-6:]
            except Exception:
                pass
            arg_txt = ' '.join(str(x) for x in list(args) + list(kwargs.values()))[:120]
            self._ctx_log('DEBUG', 'command', label, bot=bot, group=group, result='start', detail=f'sender=***{sender} args={arg_txt}')
            t0 = time.perf_counter(); replies = 0
            try:
                async for item in fn(self, event, *args, **kwargs):
                    replies += 1; yield item
                self._ctx_log('INFO', 'command', label, bot=bot, group=group, result='ok', detail=f'ms={int((time.perf_counter() - t0) * 1000)} replies={replies}')
            except Exception as exc:
                self._ctx_log('ERROR', 'command', label, bot=bot, group=group, result='error', detail=f'ms={int((time.perf_counter() - t0) * 1000)} error={type(exc).__name__}: {str(exc)[:160]}')
                raise
        return wrapper
    return deco
ALLOWED_SETTINGS = {'log_level': str, 'enable_test_mode': bool}
_button_action = getattr(filter, 'button_action', lambda *a, **k: lambda fn: fn)


def _query_arg(name, default=''):
    try:
        q = request.query
        if q is not None:
            return q.get(name, default)
    except Exception:
        pass
    try:
        q = request.args
        if q is not None:
            return q.get(name, default)
    except Exception:
        pass
    return default






class QQEventsMixin:
    """类 QQEventsMixin：qq_events_mixin 模块的数据/业务对象。"""
    def _panel_values(self) -> dict:
        """中文说明：汇总群管面板/状态展示所需的字段值。"""
        cfg = getattr(self, 'config', None)
        if not isinstance(cfg, dict):
            return {}
        else:
            out = {}
            for (section, key), target in self._PANEL_MAP.items():
                sec = cfg.get(section)
                val = sec.get(key, '__missing__') if isinstance(sec, dict) else '__missing__'
                if val == '__missing__' and target in cfg:
                        val = cfg.get(target)
                if val == '__missing__':
                    continue
                else:
                    if target == 'log_level' and isinstance(val, str):
                            val = val.upper()
                            val = 'WARN' if val == 'WARNING' else val
                    try:
                        clean = validate_global_settings({target: val})
                        out.update(clean)
                    except Exception:
                        pass
            return out
    def _set_panel_target(self, target: str, value) -> bool:
        """中文说明：设置面板的目标群/目标，写入内存状态。"""
        cfg = getattr(self, 'config', None)
        if not isinstance(cfg, dict):
            return False
        else:
            path = next((p for p, t in self._PANEL_MAP.items() if t == target), None)
            if not path:
                return False
            else:
                section, key = path
                sec = cfg.get(section)
                if not isinstance(sec, dict):
                    sec = {}
                    cfg[section] = sec
                old = sec.get(key)
                if old == value:
                    return False
                else:
                    sec[key] = value
                    return True
    def _approval_notify_enabled(self, cfg: dict | None = None, gid: str = "") -> bool:
        """统一审批通知出口开关：只看本群 approval_notify_group。"""
        if cfg is None and gid and self.store is not None:
            cfg = self.store.all_group_settings(gid)
        return bool((cfg or {}).get("approval_notify_group", False))

    def _approval_active(self, gid: str, cfg: dict | None = None) -> bool:
        """入群审批是否处于活跃状态：全局审批指令开关 或 本群审批通知开关任一开启；两者全关时事件/轮询直接早退。"""
        if cfg is None and self.store is not None:
            cfg = self.store.all_group_settings(gid)
        gs = self._settings()
        return bool(gs.get("enable_approval", True)) or self._approval_notify_enabled(cfg or {}, gid)

    def _sync_panel_initial(self) -> None:
        """中文说明：初始化面板状态，保证首次打开有可用目标。"""
        if self.store is None:
            return
        else:
            panel = self._panel_values()
            if not panel:
                self._panel_last = {}
                return
            else:
                changed = False
                effective = dict(panel)
                for key, value in panel.items():
                    dbv = self.store.get_setting(key, None)
                    if dbv is None:
                        self.store.set_setting(key, value)
                        effective[key] = value
                    else:
                        effective[key] = dbv
                        changed = self._set_panel_target(key, dbv) or changed
                if changed:
                    try:
                        save = getattr(self.config, 'save_config', None)
                        if callable(save):
                            save()
                    except Exception:
                        pass
                self._panel_last = effective
    def _approval_cache_get(self, key):
        """中文说明：读取入群审批内存缓存，避免短时间重复拉取同一批申请。"""
        try:
            item = self._approval_cache.get(key)
            if item and time.time() - float(item.get("ts") or 0) < float(item.get("ttl") or 5):
                return item.get("data")
        except Exception:
            pass
        return None
    def _approval_cache_set(self, key, data, ttl: float=5.0) -> None:
        """中文说明：写入入群审批缓存（带 TTL）。"""
        try:
            _now = time.time()
            for _k in [k for k, v in list(self._approval_cache.items()) if _now - float((v or {}).get('ts') or 0) > float((v or {}).get('ttl') or 5)]:
                self._approval_cache.pop(_k, None)
            if len(self._approval_cache) > 200:
                for _k in list(self._approval_cache)[:100]:
                    self._approval_cache.pop(_k, None)
            self._approval_cache[key] = {'ts': _now, 'ttl': float(ttl), 'data': data}
        except Exception:
            return None
    def _approval_cache_clear(self) -> None:
        """中文说明：清空审批缓存，在审批动作或配置变化后调用。"""
        try:
            self._approval_cache.clear()
        except Exception:
            return None
    async def _qgm_on_qq_event(self, kind: str, data: dict, platform_id: str = ""):
        """中文说明：QQ 原始事件总入口：先校验卸载/开关/白名单/平台，再按事件类型分派。"""
        if getattr(self, "_unloaded", False) or self.store is None:
            return
        if not bool(self._settings().get("enable_qq_event_hooks", True)):
            return
        _raw_g = str((data or {}).get("group_openid") or (data or {}).get("group_id") or "")
        _evt_umo = f"{platform_id}:GroupMessage:{_raw_g}" if platform_id and _raw_g else ""
        if not self._is_plugin_allowed_for_platform(platform_id, _evt_umo):
            self._ctx_log("DEBUG", "qq_events", kind, bot=platform_id or "-", group=_raw_g or "-",
                          result="skipped_plugin_not_enabled")
            return
        raw_gid = str(data.get("group_openid") or data.get("group_id") or data.get("group") or "")
        if not raw_gid:
            return
        gid = make_scope(platform_id, raw_gid)
        self._ctx_log("DEBUG", "qq_events", kind, bot=platform_id or "-", group=raw_gid, result="received")
        uid = str(data.get("member_openid") or data.get("openid") or data.get("user_openid") or "")
        if kind == "group_add_robot":
            self.store.ensure_group(gid, platform_id=platform_id)
            self._ensure_group_name(gid)
            self.store.audit("INFO", "qq_events", f"robot added group={gid[:8]}", actor="QQ官方系统", bot=str(platform_id or "-"), group=gid, action="机器人入群", content=f"机器人被添加到群 {gid}", result="成功")
            if bool(self._settings().get("enable_new_group_welcome", True)):
                await self._event_send_template(gid, platform_id, "msg_welcome_new_group", {"group": gid}, event_id=str(data.get("_event_id") or ""))
            if bool(self._settings().get("enable_group_add_intro", True)):
                await self._event_send_template(gid, platform_id, "msg_group_intro", {"group": gid}, event_id=str(data.get("_event_id") or ""))
            return
        if kind == "group_del_robot":
            enabled = bool(self._settings().get("enable_group_del_purge", False))
            if enabled:
                counts = self.store.purge_group(gid)
                self.store.audit("INFO", "qq_events", f"robot removed group={gid[:8]} purged={sum(counts.values())}", actor="QQ官方系统", bot=str(platform_id or "-"), group=gid, action="机器人退群", content=f"机器人被移出群 {gid}，清理本地数据 {sum(counts.values())} 条", result="成功")
            else:
                self.store.set_group_enabled(gid, False)
                self.store.audit("INFO", "qq_events", f"robot removed group={gid[:8]}", actor="QQ官方系统", bot=str(platform_id or "-"), group=gid, action="机器人退群", content=f"机器人被移出群 {gid}", result="成功")
            return
        if kind == "group_member_add" and uid:
            self.store.ensure_group(gid, platform_id=platform_id)
            self._ensure_group_name(gid)
            username = str(data.get("username") or data.get("nickname") or "")
            nick = str(data.get("member_nickname") or data.get("group_nickname") or "")
            old_row = self.store.get_member(gid, uid) or {}
            _member_info = {}
            if not username:
                username = str(old_row.get("username") or "")
            if not nick:
                nick = str(old_row.get("group_nickname") or "")
            if not username or not nick:
                try:
                    _cli = get_qq_client(self.context, platform_id)
                    if _cli is not None and hasattr(_cli, "get_group_member"):
                        _info = await _cli.get_group_member(gid, uid)
                        _member_info = _info or {}
                        username = username or str(_member_info.get("username") or _member_info.get("nickname") or "")
                        nick = nick or str(_member_info.get("nickname") or _member_info.get("group_nickname") or "")
                except Exception:
                    pass
            username = username or ("成员***" + uid[-6:])
            nick = nick or username
            avatar = str(data.get("avatar") or data.get("member_avatar") or old_row.get("avatar") or _member_info.get("avatar") or "")
            role = str(data.get("member_role") or data.get("role") or "")
            cfg = self.store.all_group_settings(gid)
            _reg_on = bool(cfg.get("member_registry_enabled", True))
            prev = self.members.observe(gid, uid, username, nick, avatar) if (self.members is not None and _reg_on) else None
            if role and _reg_on:
                try: self.store.update_member_fields(gid, uid, role=role)
                except Exception: pass
            _is_rejoin = bool(prev and prev.get("status") == "left")
            _rejoin_admin = _is_rejoin and bool(cfg.get("rejoin_notify", False))
            if bool(cfg.get("welcome_enabled", False)):
                key = "msg_welcome_rejoin" if (_is_rejoin and bool(cfg.get("rejoin_copy", True))) else "msg_welcome_after_approve"
                _suffix = self._admin_mentions(gid) if _rejoin_admin else ""
                await self._event_send_template(gid, platform_id, key, {
                    "_uid": uid, "avatar": avatar,
                    "user": username or uid, "username": username or uid, "group": gid, "short": short_openid(uid),
                    "join_count": (int(prev.get("join_count") or 0) + 1) if prev else 1,
                    "leave_count": int(prev.get("leave_count") or 0) if prev else 0}, suffix=_suffix)
            elif _rejoin_admin:
                _jc = int(prev.get("join_count") or 0) + 1
                await self._notify_event_admins(gid, platform_id,
                    f"成员 {username or uid} 重新加入本群（第 {_jc} 次入群，历史退群 {int(prev.get('leave_count') or 0)} 次）",
                    kind="rejoin_notify")
            self.store.audit("INFO", "qq_events", f"member add group={gid[:8]} tail={uid[-6:]}", actor=username or ("成员尾号 " + uid[-6:]), bot=str(platform_id or "-"), group=gid, action="成员入群", content=f"成员 {username or uid[-6:]} 加入群聊", result="成功")
            return
        if kind == "group_member_remove" and uid:
            cfg = self.store.all_group_settings(gid)
            _reg_on = bool(cfg.get("member_registry_enabled", True))
            changed = self.members.mark_left(gid, uid) if (self.members is not None and _reg_on) else False
            row = self.store.get_member(gid, uid) or {}
            uname = str(data.get("username") or data.get("nickname") or row.get("username") or ("成员***" + uid[-6:]))
            lv = int(row.get("leave_count") or 0)
            _admin_on = bool(cfg.get("member_remove_notify", False))
            if bool(cfg.get("member_leave_notify", False)):
                _vars = {"_uid": uid, "user": uname, "username": uname, "成员昵称": uname, "group": gid,
                         "short": short_openid(uid), "简短信息": short_openid(uid),
                         "join_count": int(row.get("join_count") or 0), "leave_count": lv,
                         "退群次数": lv, "今日退群": 1, "附加信息": ""}
                # 管理员提醒作为同一条退群消息末尾的 @ 管理员，不再单独发第二条
                _leave_key = "msg_member_leave_rejoin" if (lv > 1 and bool(cfg.get("rejoin_copy", True))) else "msg_member_remove_notify"
                await self._event_send_template(gid, platform_id, _leave_key, _vars,
                                                suffix=(self._admin_mentions(gid) if _admin_on else ""))
            elif _admin_on:
                await self._notify_event_admins(gid, platform_id,
                    f"成员 {uname} 退出了群聊（历史退群 {lv} 次）", kind="remove_notify")
            self.store.audit("INFO", "qq_events", f"member remove group={gid[:8]} tail={uid[-6:]}",
                             actor=uname, bot=str(platform_id or "-"), group=gid, action="成员退群",
                             content=f"成员 {uname}（{short_openid(uid)}）退出群聊", result="成功")
            return
        if kind == "group_join_request" and uid:
            cfg = self.store.all_group_settings(gid)
            # 审批功能与审批通知都关闭：不建群/不落库/不写日志/不累计待审批，直接早退
            if not self._approval_active(gid, cfg):
                return
            self.store.ensure_group(gid, platform_id=platform_id)
            self._ensure_group_name(gid)
            row = {"member_openid": uid, "username": str(data.get("username") or ""),
                   "join_request_id": str(data.get("join_request_id") or data.get("id") or ""),
                   "verify_info": _format_verify_info(data.get("verify_info") or data.get("apply_info") or ""),
                   "risk_tips": str(data.get("risk_tips") or ""),
                   "apply_at": str(data.get("apply_at") or data.get("create_time") or now_iso())}
            self.store.save_join_requests(gid, [row])
            _approval_notify_ok = self._approval_notify_enabled(cfg, gid)
            if data.get("auto_approved") or data.get("is_auto_approve"):
                if _approval_notify_ok:
                    await self._event_send_template(gid, platform_id, "msg_join_request_auto_approved",
                                                     {"成员昵称": row.get("username") or uid, "user": row.get("username") or uid,
                                                      "策略": str(data.get("strategy_name") or data.get("strategy_id") or "自动审批"),
                                                      "group": gid},
                                                     event_id=str(data.get("_event_id") or ""))
                self.store.set_join_request_status(gid, uid, "approved")
                return
            if _approval_notify_ok:
                kb = None
                if bool(cfg.get("approval_notify_buttons", True)):
                    kb = build_join_keyboard([row], permission=str(cfg.get("approval_button_permission") or "admin"),
                                             max_requests=int(cfg.get("approval_button_max_requests") or 3))
                tpl = self.store.resolve_template("msg_join_request_notify", gid)
                _is_md2 = str(tpl.get("type") or "text") == "markdown"
                # 申请人尚未入群，@ 标签会渲染成空白，这里退回昵称文本
                _at2 = _format_at(str(row.get("member_openid") or ""), str(row.get("username") or ""), False)
                _vinfo2 = _format_verify_info(row.get("verify_info"))
                _list2 = f"1. {_at2}" + (f"｜{_vinfo2[:60]}" if _vinfo2 else "")
                _vars_ev = await self._with_bot_vars({"group": gid, "count": 1, "user": row["username"],
                                                      "列表": _list2, "list": _list2}, platform_id, gid)
                _vars_ev = self._with_group_vars(_vars_ev, gid)
                text = render_variables(tpl.get("content", ""), _vars_ev)
                client = get_qq_client(self.context, platform_id)
                if client is not None and self.rate_limiter.allow_active(gid, 1):
                    try:
                        if kb:
                            try: await client.send_group_message(gid, text, keyboard=kb, markdown=True)
                            except Exception as exc:
                                self._ctx_log("WARN", "qq_events", "join_request_notify", bot=platform_id or "-", group=raw_gid, result="keyboard_failed",
                                              detail=f"error={type(exc).__name__}: {str(exc)[:120]}; fallback={'markdown' if str(tpl.get('type') or '')=='markdown' else 'text'}")
                                if str(tpl.get("type") or "") == "markdown":
                                    await client.send_group_message(gid, text, markdown=True)
                                else:
                                    await client.send_group_message(gid, text)
                        else:
                            await client.send_group_message(gid, text)
                        self.store.mark_join_request_notified(gid, uid)
                    except Exception as exc:
                        self._ctx_log("WARN", "qq_events", "join_request_notify", bot=platform_id or "-", group=raw_gid, result="failed", detail=f"error={type(exc).__name__}")
            self.store.audit("INFO", "qq_events", f"join request group={gid[:8]} tail={uid[-6:]}", actor=str(data.get("username") or ("成员尾号 " + uid[-6:])), bot=str(platform_id or "-"), group=gid, action="收到入群申请", content=f"成员 {data.get('username') or uid[-6:]} 申请入群，验证信息：{_format_verify_info(data.get('verify_info') or data.get('apply_info') or '无')}", result="待处理")
            return
        if kind == "group_member_role_update":
            role = str(data.get("member_role") or data.get("role") or "")
            if role:
                try: self.store.update_member_fields(gid, uid, role=role)
                except Exception: pass
            role_cn = {"owner": "群主", "admin": "群管理员", "administrator": "群管理员", "member": "普通成员"}.get(role.lower(), role or "未知")
            self.store.audit("INFO", "qq_events", f"member role update group={gid[:8]} tail={uid[-6:]}", actor=str(data.get("username") or ("成员尾号 " + uid[-6:])), bot=str(platform_id or "-"), group=gid, action="成员角色变更", content=f"成员 {data.get('username') or uid[-6:]} 群身份更新为：{role_cn}", result="成功")
            return
    def _event_gid(self, event) -> str:
        """把 QQ 原始 group_openid 规范化为带平台作用域的 gid：platform::group。"""
        raw = str(event.get_group_id() or '')
        try:
            pid = str(event.get_platform_id() or '')
        except Exception:
            pid = ''
        return make_scope(pid, raw)
    def _extract_mentions(self, event) -> list[dict]:
        """从消息事件/文本中提取被 @ 的成员 openid 列表。"""
        out = []
        try:
            comps = getattr(getattr(event, "message_obj", None), "message", []) or []
            self_id = str(getattr(getattr(event, "message_obj", None), "self_id", "") or "")
            sender = str(event.get_sender_id() or "")
            for c in comps:
                if type(c).__name__ not in ("At", "AtAll"):
                    continue
                qq = str(getattr(c, "qq", "") or getattr(c, "user_id", "") or "").strip()
                name = str(getattr(c, "name", "") or "").strip()
                if not qq or qq in {"all", "qq_official", self_id, sender}:
                    continue
                if not any(x["id"] == qq for x in out):
                    out.append({"id": qq, "name": name})
        except Exception:
            pass
        return out
    @staticmethod
    def _clean_mention_markup(raw: str) -> str:
        """清理消息文本里的 <@...> / qqbot-at-user 标签，便于关键词审核与展示。"""
        text = str(raw or "").strip()
        m = re.search(r'<qqbot-at-user\s+id="([^"]+)"\s*/>', text)
        if m:
            return m.group(1)
        m = re.search(r"<@!?([^>\s]+)>", text)
        if m:
            return m.group(1)
        return text.strip()
    def _find_member_by_name(self, gid: str, name: str) -> tuple[str, str]:
        """按昵称/群名片模糊查找成员；重名时返回候选，交调用方提示改用 @ 或 openid。"""
        name = str(name or "").strip().lstrip("@").strip()
        if not name:
            return "", "未指定成员"
        if self.store is None:
            return "", "SQLite 不可用"
        try:
            row = self.store.get_member(gid, name)
            if row:
                return str(row["openid"]), ""
        except Exception:
            pass
        if len(name) >= 12 and re.match(r"^[A-Za-z0-9_\-]+$", name):
            return name, ""
        try:
            rows = self.store.list_members(gid, query=name, limit=200)
        except Exception:
            rows = []
        if not rows:
            return "", f"未找到成员：{name}"
        lname = name.lower()
        exact = [r for r in rows if str(r.get("openid") or "") == name
                 or str(r.get("username") or "").lower() == lname
                 or str(r.get("group_nickname") or "").lower() == lname]
        if len(exact) == 1:
            return str(exact[0]["openid"]), ""
        pool = exact or rows
        active = [r for r in pool if str(r.get("status") or "") == "active"]
        pool = active or pool
        if len(pool) == 1:
            return str(pool[0]["openid"]), ""
        if len(exact) > 1:
            return "", f"昵称「{name}」匹配到多个成员，请直接 @成员 或使用 openid"
        return "", f"未找到昵称「{name}」，请 @成员 或使用 openid"
    def _resolve_member(self, event, gid: str, arg: str = "") -> tuple[str, str]:
        """从 @、openid、昵称等输入解析唯一成员 openid。"""
        raw = str(arg or "").strip()
        cleaned = self._clean_mention_markup(raw)
        mentions = self._extract_mentions(event)
        if cleaned != raw and cleaned:
            return cleaned, ""
        if raw.startswith("@"):
            name = raw.lstrip("@").strip()
            for m in mentions:
                if m.get("name") and m["name"].lower() == name.lower():
                    return m["id"], ""
            if len(mentions) == 1:
                return mentions[0]["id"], ""
            if not mentions or name:
                oid, err = self._find_member_by_name(gid, name)
                if oid:
                    return oid, ""
                if mentions:
                    return mentions[0]["id"], ""
                return "", err
        if not raw and mentions:
            return mentions[0]["id"], ""
        if raw:
            if any(raw == m.get("id") for m in mentions):
                return raw, ""
            oid, err = self._find_member_by_name(gid, raw)
            if oid:
                return oid, ""
            return "", err
        return "", "未指定成员"
    def _qq_client_for_group(self, group_id: str):
        """根据群记录的平台 ID 获取对应 QQ 官方 API 客户端。"""
        try:
            if self.store is None:
                return None
            g = self.store.get_group(group_id)
            pid = str((g or {}).get("platform_id") or "").strip()
            return get_qq_client(self.context, pid)
        except Exception:
            return None
    def _ensure_group_name(self, gid: str) -> None:
        """群名懒加载入口：只在 remote_name 为空时尝试拉一次，成功后不再自动拉取。

        通过内存冷却表避免接口失败时被消息事件高频重试；手动刷新群信息仍可随时覆盖。
        """
        try:
            gid = str(gid or "").strip()
            if not gid or self.store is None:
                return
            row = self.store.get_group(gid) or {}
            if not row:
                return
            if str(row.get("remote_name") or "").strip():
                return
            pid = str(row.get("platform_id") or "")
            _raw_g = str(row.get("raw_group_id") or gid.split("::", 1)[-1] or "")
            _umo = f"{pid}:GroupMessage:{_raw_g}" if pid and _raw_g else ""
            if pid and hasattr(self, "_is_plugin_allowed_for_platform") and not self._is_plugin_allowed_for_platform(pid, _umo):
                return
            now = time.time()
            attempts = getattr(self, "_group_name_attempts", None)
            if attempts is None:
                attempts = {}
                self._group_name_attempts = attempts
            if now - float(attempts.get(gid, 0) or 0) < 600:
                return
            attempts[gid] = now
            if getattr(self, "_unloaded", False):
                return
            self._spawn_bg(self._fetch_group_name_once(gid))
        except Exception:
            pass

    async def _fetch_group_name_once(self, gid: str) -> None:
        """拉取一次 QQ 官方群信息并保存 remote_name；只填空值，不覆盖已有群名。"""
        try:
            row = self.store.get_group(gid) or {} if self.store is not None else {}
            if not row or str(row.get("remote_name") or "").strip():
                return
            client = self._qq_client_for_group(gid)
            if client is None:
                return
            data = await client.get_group_info(gid)
            if self.store is None:
                return
            owner = extract_group_owner(data)
            if owner:
                self.store.set_group_owner(gid, owner)
            name = str((data or {}).get("group_name") or (data or {}).get("name") or "").strip()[:120]
            if not name:
                return
            # 竞态保护：请求期间可能已有其他路径写入了群名
            latest = self.store.get_group(gid) or row
            if str(latest.get("remote_name") or "").strip():
                return
            self.store.set_group_remote_name(gid, name)
            if not str(latest.get("alias") or "").strip():
                self.store.rename_group(gid, name)
            self._ctx_log("INFO", "groups", "group_name", bot=str(latest.get("platform_id") or "-"),
                          group=gid, result="fetched", detail=name[:60])
        except Exception as exc:
            try:
                self._ctx_log("DEBUG", "groups", "group_name", group=gid, result="failed",
                              detail=f"{type(exc).__name__}: {str(exc)[:100]}")
            except Exception:
                pass

    def _qq_client_for_event(self, event):
        """根据事件来源平台获取对应 QQ 官方 API 客户端。"""
        try:
            return self._qq_client_for_group(self._event_gid(event))
        except Exception:
            return None
    def _log_event_error(self, event, feature: str, exc, op: str='failed') -> None:
        """中文说明：记录事件处理异常，避免错误吞掉后完全没有线索。"""
        try:
            gid = self._event_gid(event)
            bot, group = self._scope_parts(gid)
            self._ctx_log('WARN', feature, op, bot=bot, group=group, result='failed', detail=f"code={getattr(exc, 'code', '-')} message={str(getattr(exc, 'message', exc))[:200]}")
        except Exception:
            return None
    def _log(self, level: str, module: str, message: str, *, bot: str = "-", group: str = "-",
             op: str = "-", result: str = "-", actor: str = "-", content: str = "") -> None:
        """中文说明：写入插件运行日志（同时进入页面日志缓冲）。"""
        try:
            cfg = self._settings() if hasattr(self, "_settings") else {}
            ranks = {"DEBUG": 10, "INFO": 20, "WARN": 30, "ERROR": 40}
            lv = str(level or "INFO").upper().replace("WARNING", "WARN")
            if ranks.get(lv, 20) < ranks.get(str(cfg.get("log_level") or "DEBUG").upper(), 10):
                return
            if bool(cfg.get("log_concise", False)):
                # 简洁模式：压制 DEBUG；INFO 仅保留决策/处罚/审核/申诉/失败等关键日志
                if lv == "DEBUG":
                    return
                if lv == "INFO":
                    _res = str(result or "").lower()
                    _op = str(op or "").lower()
                    _mod = str(module or "").lower()
                    _keep_ops = {"violation", "normal", "decision", "smart_plan", "penalty", "punish", "mute", "recall",
                                 "kick", "ban", "reject", "approve", "approved", "denied", "failed", "error",
                                 "resolved", "todo", "notify_admins"}
                    _keep_mods = {"moderation", "action", "appeal", "penalty"}
                    if not (_res in {"failed", "error", "fail"} or _op in _keep_ops or _mod in _keep_mods):
                        return
        except Exception:
            pass
        try: self.log_buffer.add(level, module, message, bot=bot, group=group, op=op, result=result, actor=actor, content=content)
        except Exception: pass
        line = format_log_line(level, module, message, bot=bot, group=group, op=op, result=result, actor=actor, content=content)
        fn = {"DEBUG": logger.debug, "INFO": logger.info, "WARN": logger.warning, "ERROR": logger.error}.get(str(level).upper(), logger.info)
        try: fn("[群管] " + line)
        except Exception: pass
        dl = getattr(self, "day_log", None)
        if dl is not None:
            try:
                if bool(self._settings().get("log_to_file", True)) if hasattr(self, "_settings") else True:
                    dl.write(level, module, message, bot=bot, group=group, op=op, result=result, actor=actor, content=content)
            except Exception: pass
    def _scope_parts(self, scope: str):
        """中文说明：把 gid 拆成 platform_id 与原始 group_openid，兼容无作用域旧 ID。"""
        try:
            b, g = split_scope(scope)
            return (b or '-', g or '-')
        except Exception:
            return ('-', str(scope or '-'))
    def _ctx_log(self, level: str, feature: str, op: str, *, bot: str='-', group: str='-', result: str='-', detail: str='', actor: str='-', content: str='') -> None:
        """中文说明：带上下文（功能/动作/机器人/群/人员/内容/结果）的结构化日志辅助。"""
        self._log(level, feature, detail, bot=bot, group=group, op=op, result=result, actor=actor, content=content)
    def _is_plugin_enabled_for_platform(self, platform_id: str, umo: str = "") -> bool:
        """兼容方法：委托给统一守卫判断实例/会话插件白名单。"""
        return is_plugin_enabled_for_platform(getattr(self, "context", None), platform_id, umo)
    def _is_qq_official_platform(self, platform_id: str) -> bool:
        """中文说明：兼容方法：委托给统一守卫判断 QQ 官方平台。"""
        return is_qq_official_platform(getattr(self, "context", None), platform_id)
    def _is_plugin_allowed_for_platform(self, platform_id: str, umo: str = "") -> bool:
        """兼容方法：委托给统一守卫做完整准入判断（含真实会话 umo）。"""
        return is_plugin_allowed_for_platform(getattr(self, "context", None), platform_id, umo)
    def _admin_mentions(self, group_id: str) -> str:
        """管理提醒名单（群主 + 已登记管理员）的 @ 前缀文本。"""
        try:
            rows = self.store.list_reminder_admins(group_id) if self.store else []
            return " ".join(f'<qqbot-at-user id="{str(r.get("user_id") or "")}" />' for r in rows[:5] if r.get("user_id"))
        except Exception:
            return ""

    async def _notify_event_admins(self, group_id: str, platform_id: str, text: str, kind: str = "member_event") -> bool:
        """@本群管理员名单发送成员事件提醒（member_remove_notify / rejoin_notify 使用）。"""
        try:
            rows = self.store.list_reminder_admins(group_id) if self.store else []
            if not rows:
                return False
            client = get_qq_client(self.context, platform_id) if hasattr(self, "context") else None
            if client is None:
                return False
            mentions = self._admin_mentions(group_id)
            msg = (mentions + " " + text).strip()
            if self.rate_limiter.allow_active(group_id, 1):
                await client.send_group_message(group_id, msg, markdown=True)
                _b, _g = self._scope_parts(group_id)
                self._ctx_log("INFO", "member", kind, bot=_b, group=_g, result="ok", detail=f"admins={len(rows)}")
                return True
        except Exception as exc:
            _b, _g = self._scope_parts(group_id)
            self._ctx_log("WARN", "member", kind, bot=_b, group=_g, result="failed", detail=f"error={type(exc).__name__}: {str(exc)[:100]}")
        return False

    def _spawn_bg(self, coro):
        """受管后台任务：卸载后拒绝新建；统一登记，terminate 时取消。"""
        if getattr(self, "_unloaded", False):
            try: coro.close()
            except Exception: pass
            return None
        try:
            loop = asyncio.get_running_loop()
            t = loop.create_task(coro)
            tasks = getattr(self, "_bg_tasks", None)
            if tasks is None:
                tasks = set(); self._bg_tasks = tasks
            tasks.add(t)
            t.add_done_callback(lambda x: tasks.discard(x))
            return t
        except Exception:
            try: coro.close()
            except Exception: pass
            return None

    def _any_platform_allowed(self) -> bool:
        """是否至少有一个 QQ 官方实例允许本插件运行；无法判断时保守返回 True。"""
        try:
            ctx = getattr(self, "context", None)
            pm = getattr(ctx, "platform_manager", None) if ctx is not None else None
            if pm is None:
                return True
            insts = getattr(pm, "platform_insts", None)
            if insts is None and hasattr(pm, "get_insts"):
                insts = pm.get_insts()
            insts = list(insts or [])
            if not insts:
                return True
            for p in insts:
                try:
                    meta = p.meta(); pid = str(getattr(meta, "id", "") or "")
                except Exception:
                    continue
                if not pid: continue
                if self._is_plugin_allowed_for_platform(pid):
                    return True
                # 按群会话 UMO 绑定的配置档案
                try:
                    if self.store is not None:
                        for row in self.store.list_groups():
                            if str(row.get("platform_id") or "") != pid: continue
                            raw = str(row.get("raw_group_id") or str(row.get("group_id") or "").split("::", 1)[-1])
                            if raw and self._is_plugin_allowed_for_platform(pid, f"{pid}:GroupMessage:{raw}"):
                                return True
                except Exception:
                    pass
            return False
        except Exception:
            return True

    def _platform_by_bot_client(self, bot_client):
        """中文说明：兼容方法：按 bot_client 反查平台实例。"""
        return platform_by_bot_client(getattr(self, "context", None), bot_client)
    def _maybe_install_qq_hooks_for_session(self, platform_id: str, umo: str) -> None:
        """会话级配置启用 v2 时，首次收到该会话消息后补装链式钩子（避免依赖平台级占位 umo）。"""
        try:
            key = f"{platform_id}|{umo}"
            seen = getattr(self, "_qq_hook_session_seen", None)
            if seen is None:
                seen = set(); self._qq_hook_session_seen = seen
            if key in seen:
                return
            seen.add(key)
            install_qq_event_support(self, self.context)
        except Exception:
            pass

    async def _retry_install_qq_events(self) -> None:
        """平台上实例可能晚于插件初始化创建；延迟重试安装 QQ 事件钩子（插件停用立即退出）。"""
        try:
            for i in range(20):
                await asyncio.sleep(3)
                if getattr(self, "_unloaded", False):
                    return
                if not bool(self._settings().get("enable_qq_event_hooks", True)):
                    return
                try:
                    n = install_qq_event_support(self, self.context)
                except Exception as exc:
                    n = 0
                    self._ctx_log("WARN", "qq_events", "retry_install", result="failed", detail=f"error={type(exc).__name__}")
                if n > 0:
                    self._ctx_log("INFO", "qq_events", "retry_install", result="ok", detail=f"attempt={i+1} instances={n}")
                    return
        except asyncio.CancelledError:
            return
        except Exception:
            pass
    def _audit_log_hook(self, level: str, module: str, message: str, *, actor: str = "-", bot: str = "-",
                        group: str = "-", action: str = "", content: str = "", result: str = "ok",
                        module_label: str = "") -> None:
        """把审计表写入同步到运行日志流/SSE，携带统一中文结构化字段。"""
        mod = str(module or "")
        feature = "audit/" + mod
        self._log(level, feature, message, bot=bot or "-", group=group or "-",
                  op=action or "audit", result=result or "ok", actor=actor or "-", content=content or message)
    async def _resolve_approval_target(self, event, arg: str) -> str:
        """Accept @mention, <@!openid>, openid, nickname, or 1-based pending index."""
        arg = str(arg or "").strip()
        cleaned = self._clean_mention_markup(arg)
        if cleaned != arg and cleaned:
            return cleaned
        mentions = self._extract_mentions(event)
        if mentions:
            if not arg or arg.startswith("@"):
                name = arg.lstrip("@").strip()
                for m in mentions:
                    if not name or (m.get("name") and m["name"].lower() == name.lower()):
                        return str(m["id"])
                return str(mentions[0]["id"])
        if arg.startswith("@"):
            oid, _err = self._resolve_member(event, self._event_gid(event), arg)
            if oid:
                return oid
        if not (arg.isdigit() and len(arg) <= 3):
            return arg
        try:
            client = self._qq_client_for_event(event)
            if client is None:
                return arg
            data = await client.get_join_requests(self._event_gid(event), limit=50)
            rows = data.get("requests") or data.get("list") or []
            idx = int(arg)
            if 1 <= idx <= len(rows):
                return str(rows[idx - 1].get("member_openid") or rows[idx - 1].get("openid") or "")
        except Exception:
            pass
        return "__INVALID_INDEX__"
    async def _resolve_join_request_id(self, gid: str, openid: str, client=None) -> str:
        """中文说明：取审批所需 join_request_id；旧记录缺失时调 QQ 列表接口补查并回写。"""
        token = ""
        try:
            if self.store is not None:
                raw = self.store.get_join_request_raw(gid, openid) or {}
                token = str(raw.get("join_request_id") or "")
        except Exception:
            token = ""
        if token or client is None:
            return token
        try:
            data = await client.get_join_requests(gid, limit=50)
            rows = data.get("requests") or data.get("list") or []
            for item in rows:
                if str(item.get("member_openid") or item.get("openid") or "") == str(openid):
                    token = str(item.get("join_request_id") or "")
                    break
            if token and self.store is not None:
                raw = self.store.get_join_request_raw(gid, openid) or {}
                raw["join_request_id"] = token
                with self.store._connect() as conn:
                    conn.execute("UPDATE join_requests SET raw_json=? WHERE group_id=? AND member_openid=?",
                                 (json.dumps(raw, ensure_ascii=False)[:20000], str(gid), str(openid)))
                    conn.commit()
        except Exception:
            pass
        return token
    def _status_payload(self) -> dict:
        """汇总插件运行状态（版本、数据库、词库、模型、缓存等）供状态命令/接口展示。"""
        checks = run_selfcheck(self.store, self.data_dir)
        bad = [c for c in checks if c.get('status') != 'ok']
        _rss = 0
        try:
            for _line in Path('/proc/self/status').read_text().splitlines():
                if _line.startswith('VmRSS:'):
                    _rss = int(_line.split()[1]); break
        except Exception:
            _rss = 0
        return {'ok': True, 'memory_mb': round(_rss / 1024.0, 1), 'version': PLUGIN_VERSION, 'plugin_name': PLUGIN_NAME, 'python': f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}', 'sqlite_available': bool(self.store), 'maintenance': self.store is None, 'selfcheck': {'total': len(checks), 'passed': len(checks) - len(bad), 'bad': len(bad)}, 'timezone': timezone_name(), 'settings': self._settings(), 'templates_available': len(DEFAULT_TEMPLATES), 'logs': self.log_buffer.stats()}
