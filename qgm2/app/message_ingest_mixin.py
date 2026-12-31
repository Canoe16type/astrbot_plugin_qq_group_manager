# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'main.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 2026-12-25 05:30:34 UTC (1798176634)

"""群消息接收 mixin。

负责消息缓存（供引用/撤回/定位发送者使用）、入口开关判断和基础权限辅助。
真正的审核、处罚、通知逻辑在 moderation_mixin.py。"""
from __future__ import annotations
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








class MessageIngestMixin:
    """类 MessageIngestMixin：message_ingest_mixin 模块的数据/业务对象。"""
    def _remember_recent(self, msg) -> None:
        """把最近消息写入内存缓存，供引用解析、撤回定位发送者使用；同时缓存附件。"""
        try:
            import re as _re
            _txt = str(getattr(msg, "text", "") or "").strip()
            # 不缓存 /群管、/群管、/举报 等命令消息，避免引用图片 URL 反查时把命令发送者误当目标作者
            if _re.search(r'(^|\s)/?(群管?|举报|approve|reject)\b', _txt):
                return
            images, files, voices = [], [], []
            file_names = {}
            for att in (getattr(msg, "attachments", None) or []):
                try:
                    src = str(getattr(att, "url", "") or getattr(att, "path", "") or "")
                    if not src:
                        continue
                    kind = str(getattr(att, "kind", "") or "").lower()
                    if kind == "image": images.append(src)
                    elif kind == "voice": voices.append(src)
                    elif kind == "file":
                        files.append(src)
                        if getattr(att, "name", ""): file_names[src] = str(att.name)
                except Exception:
                    pass
            cache = self._recent_msgs.setdefault(msg.group_id, [])
            # 控制常驻内存：文本截断、每类附件最多 6 个、每群 80 条、最多 200 个群
            rec = {"id": msg.message_id, "sender": msg.user_id, "sender_name": str(msg.username or "")[:80],
                   "text": str(msg.text or "")[:1200], "images": list(images[:6]), "files": list(files[:6]),
                   "voices": list(voices[:6]), "file_names": dict(list(file_names.items())[:12]), "ts": time.time()}
            cache.append(rec)
            try: self.store.save_recent_message(msg.group_id, rec)
            except Exception: pass
            if len(cache) > 80:
                del cache[:-80]
            if len(self._recent_msgs) > 200:
                for k in list(self._recent_msgs)[:50]:
                    self._recent_msgs.pop(k, None)
        except Exception:
            pass
    async def _impl_on_group_message(self, event: AstrMessageEvent):
        """中文说明：群消息主链路：校验平台准入 → 缓存消息 → 解析引用/附件 → 审核 → 处罚/通知。"""
        msg = from_event(event)
        if msg is None:
            return
        try:
            _pname = str(event.get_platform_name() or "").lower()
            if _pname and not _pname.startswith("qq_official"):
                return
        except Exception:
            pass
        _plugins_name = getattr(event, "plugins_name", None)
        if _plugins_name is not None and PLUGIN_NAME not in _plugins_name:
            return
        try:
            if hasattr(self, "context") and getattr(self, "context", None) is not None and hasattr(self.context, "get_config"):
                _umo_evt = str(getattr(event, "unified_msg_origin", "") or "")
                _evt_pid = str(event.get_platform_id() or "")
                if not self._is_plugin_allowed_for_platform(_evt_pid, _umo_evt):
                    return
                try:
                    self._maybe_install_qq_hooks_for_session(_evt_pid, _umo_evt)
                except Exception:
                    pass
        except Exception:
            pass
        self._remember_recent(msg)
        try:
            if self.store is None:
                return
            gid = str(msg.group_id or "")
            if not gid:
                return
            # 群消息日流量：用于总览「群消息数 / 活跃群聊」图表
            try:
                from ..core.timeutil import today_str
                self.store.add_traffic(gid, today_str(), 1)
                self._ensure_group_name(gid)
            except Exception:
                pass
            text = str(msg.text or "").strip()
            if text.startswith(("/", "／")):
                return
            _b0, _g0 = self._scope_parts(gid)
            # 群消息接收记录（DEBUG 级别，避免默认刷屏；带发送者与消息内容，便于回溯“发了什么”）
            self._ctx_log("DEBUG", "message", "receive", bot=_b0, group=_g0, result="ok",
                          actor=str(msg.username or short_openid(msg.user_id)), content=f"消息内容：{str(text or '[非文本消息]')[:200]}")
            cfg = self.store.all_group_settings(gid)
            if not bool(cfg.get("audit_enabled", False)):
                return
            if bool(self._settings().get("enable_test_mode", False)):
                _b, _g = self._scope_parts(gid)
                self._ctx_log("INFO", "moderation", "auto_skip", bot=_b, group=_g, result="test_mode")
                return
            attachments = list(getattr(msg, "attachments", None) or [])
            images = [str(getattr(a, "url", "") or getattr(a, "path", "") or "") for a in attachments
                      if str(getattr(a, "kind", "") or "").lower() == "image"]
            images = [u for u in images if u]
            if attachments and (not text or any(str(getattr(a, "kind", "") or "").lower() in {"file", "voice"} for a in attachments)):
                _mb, _mg = self._scope_parts(gid)
                try:
                    def _m_log(status, kind, detail):
                        self._ctx_log("WARN" if status in ("failed", "empty") else "INFO", "media", f"auto_{kind}", bot=_mb, group=_mg, result=status, detail=detail)
                    gathered = await collect_media_text(attachments,
                        enable_file_text=bool(cfg.get("enable_file_text", False)),
                        file_max_mb=int(cfg.get("file_max_mb") or 5), downloader=download_media,
                        enable_voice_text=bool(cfg.get("enable_voice_text", False)),
                        stt_fn=self._stt_transcribe, voice_max_seconds=int(cfg.get("voice_max_seconds") or 60), on_event=_m_log)
                    if str(gathered or "").strip():
                        text = (text + "\n" + str(gathered).strip()).strip() if text else str(gathered).strip()
                    else:
                        self._ctx_log("WARN", "media", "auto_media", bot=_mb, group=_mg, result="empty",
                                      content=f"消息附件未提取到文字：文件 {sum(1 for a in attachments if str(getattr(a,'kind','')).lower()=='file')} 个，语音 {sum(1 for a in attachments if str(getattr(a,'kind','')).lower()=='voice')} 条",
                                      detail=f"file_text={bool(cfg.get('enable_file_text', False))} voice_text={bool(cfg.get('enable_voice_text', False))}")
                except Exception as exc:
                    self._ctx_log("WARN", "media", "auto_media", bot=_mb, group=_mg, result="failed",
                                  content=f"消息附件解析异常：{type(exc).__name__}: {str(exc)[:120]}")
            if not text and not images:
                return
            extra_kw = self.lexicons.keywords_for_group(gid) if self.lexicons else []
            meta = {"msg_id": msg.message_id, "reporter": "", "target_name": msg.username}
            res = None
            if text:
                res = await self.pipeline.handle_text_async(gid, msg.user_id, text, msg.username,
                                                            extra_kw, force=False, origin="auto", meta=meta)
            vision_out = None
            if images and bool(cfg.get("enable_vision", False)) and ((res or {}).get("result") != "violation"):
                from ..adapters.astrbot.events import normalize_media_url as _nurl
                urls = []
                for u in images:
                    nu = str(_nurl(u))
                    if nu.startswith(("http://", "https://")) and nu not in urls: urls.append(nu)
                urls = urls[:4]
                if urls:
                    vision_out = await self._vision_review(gid, urls, cfg)
                else:
                    _vb, _vg = self._scope_parts(gid)
                    self._ctx_log("WARN", "vision", "auto_skipped", bot=_vb, group=_vg, result="no_url",
                                  content=f"消息有 {len(images)} 张图片，但没有可公网访问的图片 URL，无法视觉审核",
                                  detail=f"sample={str([str(x)[:80] for x in images[:2]])}")
            if vision_out and vision_out.get("result") == "violation" and (res or {}).get("result") != "violation":
                vid = self.store.record_verdict(gid, "violation", user_id=msg.user_id, source="auto:vision", matched=[],
                    reason=str(vision_out.get("reason") or ""), action="dry_run" if cfg.get("dry_run", True) else "pending",
                    content_text=text or "[图片]", dry_run=1 if cfg.get("dry_run", True) else 0,
                    msg_id=msg.message_id, reporter="", target_name=msg.username)
                res = {"result": "violation", "source": "vision", "matched": [], "reason": str(vision_out.get("reason") or ""),
                       "cache_hit": False, "verdict_id": vid}
            elif (not text) and images and not bool(cfg.get("enable_vision", False)):
                return
            if not res or res.get("result") != "violation":
                return
            vid = int(res.get("verdict_id") or 0)
            _b1, _g1 = self._scope_parts(gid)
            _why = str(res.get("reason") or "")[:160]
            _hit = "、".join(str(x) for x in (res.get("matched") or [])[:3]) or "模型/图片审核"
            self._ctx_log("INFO", "moderation", "violation", bot=_b1, group=_g1, result="violation",
                          actor=str(msg.username or short_openid(msg.user_id)),
                          content=f"判定违规：命中 {_hit}；原因：{_why or '无'}；原消息：{str(text or '[图片]')[:160]}（判定ID：{vid}）")
            if self.store is not None:
                self.store.audit("WARN", "moderation", f"violation group={_g1[:8]} id={vid}",
                                 actor=str(msg.username or short_openid(msg.user_id)), bot=_b1, group=_g1,
                                 action="判定违规",
                                 content=f"命中：{_hit}；原因：{_why or '无'}；原消息：{str(text or '[图片]')[:140]}（判定ID：{vid}）",
                                 result="违规")
            test_mode = bool(self._settings().get("enable_test_mode", False))
            dry = bool(cfg.get("dry_run", True)) or test_mode
            target = {"user_id": msg.user_id, "message_id": msg.message_id, "username": msg.username, "group_id": gid}
            if dry:
                if vid:
                    self.store.update_verdict_fields(vid, action="dry_run", executed=0, dry_run=1, skipped_reason="dry_run")
                return
            out = await self._report_execute_action(event, gid, target, cfg, res)
            action = str(out.get("action") or "none")
            matched = list(res.get("matched") or [])
            reason = str(res.get("reason") or "")
            matched_text = ",".join(matched[:3])
            _sev_cn = {"high": "严重", "medium": "中度", "low": "轻微"}.get(str(out.get("severity") or res.get("severity") or ""), "违规")
            _rule_txt = matched_text or str(res.get("category_public") or res.get("category_label") or "") or reason or "模型语义判定"
            _next_min = int(out.get("minutes") or 0) or max(1, int(int(self._settings().get("default_mute_seconds") or 600) // 60))
            variables = {"user": msg.username or msg.user_id, "group": gid,
                         "at": f"<@!{msg.user_id}>" if msg.user_id else (msg.username or "群成员"),
                         "rule": _rule_txt, "duration": f"{int(out.get('minutes') or 0)} 分钟" if out.get("minutes") else "未禁言",
                         "action": action, "reason": reason or "命中审核规则",
                         "severity": _sev_cn, "severity_label": str(res.get("severity_label") or _sev_cn),
                         "category": str(res.get("category_public") or _sev_cn), "category_public": str(res.get("category_public") or ""),
                         "next": f"{_next_min} 分钟", "count": int(out.get("prior_offenses") or 0) + 1,
                         "basis_detail": "命中关键词" if matched_text else ("图片审核" if str(res.get("source") or "") == "vision" else "模型语义判定")}
            if out.get("todo"):
                if vid:
                    self.store.update_verdict_fields(vid, action="pending_review", executed=1 if out.get("recall") else 0,
                        dry_run=0, skipped_reason=str(out.get("reason") or "smart_todo"),
                        prior_offenses=int(out.get("prior_offenses") or 0), severity=str(out.get("severity") or ""))
                return
            if not out.get("executed"):
                return
            if vid:
                self.store.update_verdict_fields(vid, action=action, executed=1, dry_run=0,
                    ban_seconds=int(out.get("seconds") or 0), prior_offenses=int(out.get("prior_offenses") or 0),
                    severity=str(out.get("severity") or ""), skipped_reason="")
            if str(res.get("source") or "") == "keyword_variant":
                vkey = "mod_variant_recalled" if (out.get("recall") or out.get("mute")) else "mod_variant_logged"
                await self._report_send(event, vkey, {**variables, "方式": ",".join(x.replace("变体:", "") for x in matched) or "变体写法"}, "疑似变体命中，已处理。")
            elif out.get("mute"):
                hit_key = "mod_hit" if matched else ("mod_hit_semantic" if res.get("category_code") else "mod_hit_general")
                await self._report_send(event, hit_key, variables, f"已处理：{variables['user']}，{variables['duration']}，原因：{reason or '命中规则'}")
            elif out.get("warn") or action in {"notice", "recall_warn", "recall_mute"}:
                await self._report_send(event, "msg_mod_warn", variables, f"已警告：{variables['user']} {reason or '违反群规'}")
            if bool(cfg.get("appeal_enabled", False)) and vid:
                await self._send_appeal_prompt(event, gid, vid, variables)
        except Exception as exc:
            try:
                _b, _g = self._scope_parts(msg.group_id)
                self._ctx_log("ERROR", "message", "handle", bot=_b, group=_g, result="error", detail=f"{type(exc).__name__}: {str(exc)[:160]}")
            except Exception:
                pass
    def _feature_on(self, key: str) -> bool:
        """判断某功能在本群是否开启（全局开关与群级覆盖合并后）。"""
        return bool(self._settings().get(key, True))
    def _is_admin(self, event: AstrMessageEvent) -> bool:
        """判断事件发送者是否为本群管理员/主人。"""
        settings = self._settings() if hasattr(self, '_settings') else {}
        result = permission_is_admin(event, settings, self.context)
        try:
            sid = str(event.get_sender_id() or '')
            _bot = str(event.get_platform_id() or '-')
            _raw = str(event.get_group_id() or '-')
            # 群主默认视为本群管理员（来自群信息 owner_openid）
            if not result and getattr(self, "store", None) is not None and sid:
                try:
                    _gid = self._event_gid(event)
                    _owner = self.store.get_group_owner(_gid)
                    if _owner and str(_owner).strip() == sid:
                        result = True
                except Exception:
                    pass
            if result:
                self._ctx_log('DEBUG', 'permission', 'admin_check', bot=_bot, group=_raw, result='allowed', detail=f'sender_tail={short_openid(sid)}')
            else:
                self._ctx_log('INFO', 'permission', 'denied', bot=_bot, group=_raw, result='denied', detail=f'sender_tail={short_openid(sid)}')
        except Exception:
            pass
        return result
    def _settings(self) -> dict:
        """读取生效中的群设置（群级覆盖 + 默认值）。"""
        defaults = {'log_level': 'DEBUG', 'log_concise': False, 'log_retention_days': 14, 'audit_retention_days': 90, 'enable_test_mode': False, 'auto_backup': True, 'backup_retention_days': 7, 'backup_max_count': 20, 'storage_max_mb': 512, 'cleanup_interval_seconds': 21600, 'approval_poll_seconds': 60, 'common_ban': categories.DEFAULT_COMMON_BAN, 'approval_notify_buttons': True, 'approval_button_permission': 'admin', 'approval_button_max_requests': 3, 'enable_qq_event_hooks': True, 'enable_new_group_welcome': True, **{'enable_group_add_intro': True, 'enable_group_del_purge': False, 'log_to_file': True, 'smart_penalty': False, 'smart_tier_bump_at': 2, 'smart_force_mute_priors': 5, 'smart_max_multiplier': 3, 'confidence_threshold': 0.75, 'warn_confidence_threshold': 0.6, 'max_mute_seconds': 604800, 'admin_use_astrbot_admin': True, 'admin_use_qq_role': True, 'admin_mode': 'any', 'admin_openids': [], 'target_group_openids': [], 'enable_mute': True, 'enable_recall': True}, **{'enable_approval': True, 'default_mute_reason': '违反群规', 'default_mute_seconds': 600, 'verdict_max_records': 5000, 'verdict_retention_days': 30, 'image_keep_days': 7, 'recall_history_max_per_group': 200, 'default_model': '', 'fallback_model': '', 'vision_model': '', 'stt_provider_id': '', 'model_timeout_seconds': 30, 'model_max_retries': 1, 'model_cache_enabled': True, 'model_cache_ttl_hours': 168, 'model_cache_max_rows': 5000, 'model_cache_min_confidence': 0.7}, **{'model_cache_include_context': False, 'image_max_mb': 5, 'image_quota_mb': 200, 'log_max_entries': 1000, 'lexicon_upstream_url': '', 'lexicon_upstream_mirror': '', 'lexicon_upstream_force_mirror': False, 'lexicon_upstream_auto_enable': False, 'lexicon_upstream_update_hours': 0}}
        if self.store:
            defaults.update(self.store.all_settings())
        if self.store:
            panel = self._panel_values()
            last = getattr(self, '_panel_last', None)
            if last is not None and panel:
                    for key, value in panel.items():
                        if last.get(key) != value:
                            self.store.set_setting(key, value)
                            defaults[key] = value
                    self._panel_last = panel
        return defaults
