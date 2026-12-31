# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'main.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 2026-12-25 05:30:34 UTC (1798176634)

"""QQ官机群管理 2.0 插件入口。

这里只负责：
1. 插件生命周期（initialize / terminate）
2. 向 AstrBot 注册消息、命令、按钮等入口装饰器
3. 把实际逻辑转发给 runtime / command / web mixin

注意：任何新增入口都必须先经过 qgm2.app.guards 的双重校验：
- 当前机器人实例的插件白名单（plugin_set / disabled_plugins）
- 平台类型只允许 QQ 官方机器人。"""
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
from .qgm2.core.selfcheck import run_selfcheck, run_repair
from .qgm2.core.observability import LogBuffer, format_log_line
from .qgm2.core.day_log import DailyFileLogger
from .qgm2.core.evidence import EvidenceService
from .qgm2.core.appeals import AppealService
from .qgm2.core.penalties import PenaltyService
from .qgm2.core.storage import SQLiteStore, StorageUnavailable
from .qgm2.adapters.web.routes import register_routes
from .qgm2.adapters.astrbot.events import from_event, extract_quote
from .qgm2.adapters.astrbot.platforms import get_qq_client
from .qgm2.adapters.astrbot.qq_api import QQAPIError
from .qgm2.core.pipeline import ModerationPipeline
from .qgm2.core.members import MemberService
from .qgm2.core.lexicon import LexiconService, seed_builtin_lexicons, lexicon_item_count, parse_lexicon_document, canonical_lexicon_json
from .qgm2.core.rules import RulesService
from .qgm2.core.settings import validate_group_settings, validate_global_settings, GROUP_DEFAULTS
from .qgm2.core.permissions import is_admin as permission_is_admin
from .qgm2.core.stats import StatsService
from .qgm2.core.rate_limit import MessageRateLimiter
from .qgm2.core.buttons import build_join_keyboard, build_appeal_keyboard, parse_join_action, OP_APPROVE, APPEAL_PREFIX, APPEAL_AI_PREFIX, APPEAL_ADMIN_PREFIX
from .qgm2.core.scope import make_scope, split_scope
from .qgm2.adapters.astrbot.qq_events import install_qq_event_support, uninstall_qq_event_support
from .qgm2.core.dedup import DedupCache
from .qgm2.core.concurrency import AsyncGate
from .qgm2.core.media_ingest import collect_media_text
from .qgm2.core.media_download import download_media
from .qgm2.core.vision import build_vision_prompt, normalize_vision_result
from .qgm2.core.netguard import is_safe_url_async
from .qgm2.core.backup import backup_sqlite, list_backups, restore_sqlite, prune_backups, delete_backup, import_backup, backup_file_path, MAX_IMPORT_BYTES
from .qgm2.core.moderation import ModerationEngine, normalize_text
from .qgm2.core.templates import DEFAULT_TEMPLATES, render_variables, validate_template_fields, VAR_LABELS, CATEGORY_ORDER
from .qgm2.core import rule_templates
from .qgm2.core import categories
from .qgm2.core.penalty import plan_penalty, severity_seconds
from .qgm2.core.common import (
    PLUGIN_NAME, PLUGIN_VERSION, L_ACTION_CN, _split_id_tokens, _to_rfc3339,
    _parse_json_loose, _format_at, _format_verify_info, _format_selfcheck,
    short_openid,
)
from .qgm2.interfaces.astrbot.web_handlers import WebAPIHandlers
from .qgm2.app.tasks import BackgroundTasks
from .qgm2.app.guards import (
    is_plugin_enabled_for_platform, is_qq_official_platform,
    is_plugin_allowed_for_platform, platform_by_bot_client,
)
from .qgm2.adapters.astrbot.profile_hook_mixin import ProfileHookMixin
from .qgm2.interfaces.astrbot.command_impls import CommandImpls
from .qgm2.core.timeutil import configure_from_astrbot
from .qgm2.app.runtime_mixin import RuntimeMixin
def _traced_command(label: str):
    def deco(fn):
        @functools.wraps(fn)
        async def wrapper(self, event, *args, **kwargs):
            bot = group = '-'; sender = ''; actor = '群成员'
            try:
                gid = self._event_gid(event); bot, group = self._scope_parts(gid)
                sender = str(event.get_sender_id() or '')[-6:]
                try:
                    actor = str(event.get_sender_name() or '') or ('成员尾号 ' + sender)
                except Exception:
                    actor = '成员尾号 ' + sender if sender else '群成员'
            except Exception:
                pass
            arg_txt = ' '.join(str(x) for x in list(args) + list(kwargs.values()))[:120]
            # detail 保留 args= 便于排查/旧测试，中文展示通过 content 与格式化器输出
            self._ctx_log('INFO', 'command', label, bot=bot, group=group, result='start', actor=actor, content=f'执行命令 /群管 {label}，参数：{arg_txt or "无"}', detail=f'sender=***{sender} args={arg_txt}')
            t0 = time.perf_counter(); replies = 0
            try:
                async for item in fn(self, event, *args, **kwargs):
                    replies += 1; yield item
                self._ctx_log('INFO', 'command', label, bot=bot, group=group, result='ok', actor=actor, content=f'命令 /群管 {label} 执行完成，返回 {replies} 条回复', detail=f'ms={int((time.perf_counter() - t0) * 1000)} replies={replies}')
                if getattr(self, 'store', None) is not None:
                    self.store.audit('INFO', 'command', f'command {label} replies={replies}', actor=actor, bot=bot, group=group,
                                     action=f'命令：{label}', content=f'参数：{arg_txt or "无"}；执行成功，返回 {replies} 条回复', result='成功')
            except Exception as exc:
                self._ctx_log('ERROR', 'command', label, bot=bot, group=group, result='error', actor=actor, content=f'命令 /群管 {label} 执行失败：{type(exc).__name__}: {str(exc)[:160]}', detail=f'ms={int((time.perf_counter() - t0) * 1000)} error={type(exc).__name__}: {str(exc)[:160]}')
                if getattr(self, 'store', None) is not None:
                    self.store.audit('ERROR', 'command', f'command {label} error', actor=actor, bot=bot, group=group,
                                     action=f'命令失败：{label}', content=f'参数：{arg_txt or "无"}；失败：{type(exc).__name__}: {str(exc)[:140]}', result='失败')
                raise
        return wrapper
    return deco
ALLOWED_SETTINGS = {'log_level': str, 'enable_test_mode': bool}
_button_action = getattr(filter, 'button_action', lambda *a, **k: lambda fn: fn)


def _query_arg(name, default=''):
    """统一读取 Web 请求 query 参数，兼容测试环境对 request 的替换。"""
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


# 插件主类：自身只保留生命周期和 AstrBot 入口；具体能力由右侧 mixin 组合提供
class QQGroupManagerPlugin(Star, WebAPIHandlers, BackgroundTasks, ProfileHookMixin, CommandImpls, RuntimeMixin):
    """类 QQGroupManagerPlugin：main 模块的数据/业务对象。"""
    def __init__(self, context: Context, config: AstrBotConfig | None=None):
        """初始化插件对象：准备数据目录、日志和日志缓冲，具体服务在 initialize 中延迟装配。"""
        super().__init__(context)
        self.context = context
        self.config = config or {}
        try:
            # 按 AstrBot 官方 storage 指南：优先使用 StarTools.get_data_dir() 获取插件专属数据目录
            self.data_dir = Path(StarTools.get_data_dir(PLUGIN_NAME))
            self.data_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            from astrbot.api.util import get_astrbot_data_path
            self.data_dir = Path(get_astrbot_data_path()) / "plugin_data" / PLUGIN_NAME
            self.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = None
        self.moderation = ModerationEngine()
        self.pipeline = None
        self.members = None
        self.lexicons = None
        self.rules = None
        self.log_buffer = LogBuffer(1000)
        self.rate_limiter = MessageRateLimiter(passive_max=5)
        self.dedup = DedupCache(maxsize=5000, ttl=300)
        self.gate = None
        self._traffic = {}
        self.evidence = None
        self.appeals = None
        self.penalties = None
        self.stats = None
        self._import_lock = False
        self._recent_msgs = {}
        self._report_guard = {}
        self._report_task = None
        self._task_qq_install = None
        self._cleanup_task = None
        self._report_sent = {}
        self._lexicon_last_fetch = 0.0
        self._approval_poll_last = {}
        self._report_pending = set()
        self._approval_cache = {}
        self._records_cd = {}
        self._log_stream_count = 0
        self._model_metrics = {'calls': 0, 'failures': 0, 'retries': 0, 'prompt_tokens': 0, 'completion_tokens': 0, 'cached_tokens': 0}
        try:
            self.store = SQLiteStore(self.data_dir / 'qgm2.sqlite3')
            self.store.init()
            self.pipeline = ModerationPipeline(self.store, self.moderation, self._call_moderation_model)
            self.members = MemberService(self.store)
            self.lexicons = LexiconService(self.store)
            if self.pipeline is not None:
                self.pipeline.lexicons = self.lexicons
            self.rules = RulesService(self.store)
            _cfg = self._settings()
            self.evidence = EvidenceService(self.store, self.data_dir, max_bytes=int(_cfg.get('image_max_mb') or 5) * 1024 * 1024, keep_days=int(_cfg.get('image_keep_days') or 7), quota_bytes=int(_cfg.get('image_quota_mb') or 200) * 1024 * 1024)
            self.appeals = AppealService(self.store)
            if self.pipeline is not None:
                self.pipeline.log_fn = self._log
            self.penalties = PenaltyService(self.store)
            self.stats = StatsService(self.store)
        except StorageUnavailable:
            self.store = None
            logger.warning('[群管] Python sqlite3 不可用，进入维护模式；1.x 数据未被修改')
        except Exception as exc:
            self.store = None
            logger.warning(f'[群管] 数据库初始化失败：{type(exc).__name__}')
        try:
            register_routes(self, PLUGIN_NAME)
        except Exception as exc:
            logger.warning(f'[群管] Web API 注册失败：{type(exc).__name__}')
    async def initialize(self) -> None:
        """插件启动入口：初始化 SQLite、内置词库、服务、事件 hook、头像 hook 和后台任务。"""
        self._unloaded = False
        self._bg_tasks = set()
        self._hooks_toggle_state = True
        # 统一使用 AstrBot 配置的时区（如 Asia/Shanghai），不在插件内硬编码时区
        try:
            configure_from_astrbot(self.context)
        except Exception:
            pass
        checks = run_selfcheck(self.store, self.data_dir)
        bad = [c for c in checks if c.get("status") != "ok"]
        if self.store is not None:
            self._sync_panel_initial()
            try:
                seeded = seed_builtin_lexicons(self.store, Path(__file__).resolve().parent / "lexicons")
                if seeded:
                    self._log("INFO", "lexicon", f"seeded builtin lexicons={seeded}", op="seed", result="ok")
            except Exception as exc:
                self._log("WARN", "lexicon", f"seed failed error={type(exc).__name__}: {str(exc)[:120]}", op="seed", result="failed")
            # 1.x -> 2.0 旧数据文件自动适配迁移（首次检测到旧数据目录时执行；只补缺失，不覆盖已有数据）
            try:
                if self.store.get_setting("migration_v1_done", None) is None:
                    from .qgm2.core.migration_v1 import migrate_v1_data, find_v1_data_dir
                    _old_dir = find_v1_data_dir(self.data_dir)
                    if _old_dir is not None:
                        _ms = migrate_v1_data(self.store, self.data_dir, _old_dir)
                        self.store.set_setting("migration_v1_done", json.dumps(_ms, ensure_ascii=False))
                        self._log("INFO", "migration", "v1_data_migrated", op="migrate", result="ok",
                                  content=f"已自动适配 1.x 数据：群 {_ms.get('groups')} / 成员 {_ms.get('members')} / 设置 {_ms.get('settings')} / 群规 {_ms.get('rules')} / 模板 {_ms.get('templates')} / 判定 {_ms.get('verdicts')} / 申诉 {_ms.get('appeals')} / 词库 {_ms.get('lexicons')}")
                from .qgm2.core.migration_v1 import repair_v1_group_metadata, find_v1_data_dir as _find_old
                _old_dir = _find_old(self.data_dir)
                if _old_dir is not None:
                    _fixed = repair_v1_group_metadata(self.store, _old_dir)
                    if _fixed:
                        self._log("INFO", "migration", "v1_group_meta_repaired", op="migrate", result="ok",
                                  content=f"已修正 {_fixed} 个迁移群名/伪群名映射")
            except Exception as exc:
                self._log("WARN", "migration", "v1_data_migrate_failed", op="migrate", result="failed",
                          content=f"1.x 数据迁移失败：{type(exc).__name__}: {str(exc)[:160]}")
            try:
                self.log_buffer = LogBuffer(int(self._settings().get("log_max_entries") or 1000))
            except Exception:
                pass
            try:
                self.day_log = DailyFileLogger(self.data_dir)
                try: self.day_log.prune(int(self._settings().get("log_retention_days") or 14))
                except Exception: pass
                self.store.audit_hook = self._audit_log_hook
                self._ctx_log("INFO", "system", "logger_init", result="ok", detail=f"version={PLUGIN_VERSION}")
            except Exception:
                pass
            if bool(self._settings().get("enable_qq_event_hooks", True)):
                try:
                    n = install_qq_event_support(self, self.context)
                    self._ctx_log("INFO", "qq_events", "install", result="ok", detail=f"instances={n}")
                    if n == 0 and getattr(self, "_task_qq_install", None) is None:
                        try:
                            self._task_qq_install = asyncio.create_task(self._retry_install_qq_events())
                        except Exception:
                            self._task_qq_install = None
                except Exception as exc:
                    self._ctx_log("WARN", "qq_events", "install", result="failed", detail=f"error={type(exc).__name__}")
        try:
            self._install_botpy_profile_hook()
        except Exception:
            pass
        if self.store is not None and (self._report_task is None or self._report_task.done()):
            try:
                self._report_task = asyncio.create_task(self._report_loop())
            except Exception:
                self._report_task = None
        if self.store is not None and (self._cleanup_task is None or self._cleanup_task.done()):
            try:
                self._cleanup_task = asyncio.create_task(self._cleanup_loop())
            except Exception:
                self._cleanup_task = None
        logger.info(
            f"[群管] 初始化完成 version={PLUGIN_VERSION} "
            f"python={sys.version_info.major}.{sys.version_info.minor} "
            f"sqlite={'ok' if self.store else 'unavailable'} "
            f"checks={len(checks)} bad={len(bad)}"
        )
    async def terminate(self) -> None:
        """插件停用/卸载/重载入口：先标记失活，再取消全部后台任务并还原钩子。"""
        self._unloaded = True
        # 取消所有受管后台任务（头像采集/群名懒加载等）
        try:
            _bgs = list(getattr(self, "_bg_tasks", set()) or [])
            for _t in _bgs:
                try: _t.cancel()
                except Exception: pass
            if _bgs:
                try: await asyncio.gather(*_bgs, return_exceptions=True)
                except Exception: pass
            self._bg_tasks = set()
        except Exception:
            pass
        for attr in ('_report_task', '_cleanup_task', '_task_qq_install'):
            task = getattr(self, attr, None)
            if task is not None and (not task.done()):
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                except Exception:
                    pass
            if attr == '_report_task': self._report_task = None
            elif attr == '_cleanup_task': self._cleanup_task = None
            else: self._task_qq_install = None
        try:
            # 还原链式 QQ 事件钩子，避免停用/重载后继续影响事件或其他插件
            uninstall_qq_event_support()
        except Exception:
            pass
    _PANEL_MAP = {('admin', 'admin_mode'): 'admin_mode', ('admin', 'admin_use_astrbot_admin'): 'admin_use_astrbot_admin', ('admin', 'admin_use_qq_role'): 'admin_use_qq_role', ('admin', 'admin_openids'): 'admin_openids', ('log', 'log_level'): 'log_level', ('log', 'log_retention_days'): 'log_retention_days', ('model', 'default_model'): 'default_model', ('model', 'fallback_model'): 'fallback_model', ('model', 'vision_model'): 'vision_model', ('model', 'stt_provider_id'): 'stt_provider_id', ('storage', 'auto_backup'): 'auto_backup', ('storage', 'backup_retention_days'): 'backup_retention_days', ('storage', 'cleanup_interval_seconds'): 'cleanup_interval_seconds', ('storage', 'approval_poll_seconds'): 'approval_poll_seconds', ('storage', 'verdict_retention_days'): 'verdict_retention_days', ('storage', 'audit_retention_days'): 'audit_retention_days', ('storage', 'enable_test_mode'): 'enable_test_mode', ('storage', 'approval_join_event_mode'): 'approval_join_event_mode', ('storage', 'approval_poll_interval_fallback'): 'approval_poll_interval_fallback', ('log', 'log_concise'): 'log_concise', ('log', 'log_to_file'): 'log_to_file', ('log', 'enable_qq_event_hooks'): 'enable_qq_event_hooks', ('log', 'enable_new_group_welcome'): 'enable_new_group_welcome', ('log', 'enable_group_add_intro'): 'enable_group_add_intro', ('log', 'enable_group_del_purge'): 'enable_group_del_purge', ('model', 'model_timeout_seconds'): 'model_timeout_seconds', ('model', 'model_max_retries'): 'model_max_retries', ('model', 'model_cache_enabled'): 'model_cache_enabled', ('model', 'model_cache_ttl_hours'): 'model_cache_ttl_hours', ('model', 'model_cache_max_rows'): 'model_cache_max_rows', ('model', 'model_cache_min_confidence'): 'model_cache_min_confidence', ('model', 'model_cache_include_context'): 'model_cache_include_context', ('compat', 'enable_mute'): 'enable_mute', ('compat', 'enable_recall'): 'enable_recall', ('compat', 'enable_approval'): 'enable_approval', ('compat', 'default_mute_reason'): 'default_mute_reason', ('compat', 'default_mute_seconds'): 'default_mute_seconds', ('compat', 'target_group_openids'): 'target_group_openids', ('compat', 'recall_history_max_per_group'): 'recall_history_max_per_group', ('compat', 'smart_penalty'): 'smart_penalty', ('compat', 'confidence_threshold'): 'confidence_threshold', ('compat', 'warn_confidence_threshold'): 'warn_confidence_threshold', ('compat', 'max_mute_seconds'): 'max_mute_seconds', ('compat', 'smart_tier_bump_at'): 'smart_tier_bump_at', ('compat', 'smart_force_mute_priors'): 'smart_force_mute_priors', ('compat', 'smart_max_multiplier'): 'smart_max_multiplier', ('compat', 'common_ban'): 'common_ban', ('compat', 'verdict_max_records'): 'verdict_max_records', ('compat', 'image_keep_days'): 'image_keep_days', ('compat', 'image_max_mb'): 'image_max_mb', ('compat', 'image_quota_mb'): 'image_quota_mb', ('compat', 'log_max_entries'): 'log_max_entries', ('lexicon', 'lexicon_upstream_url'): 'lexicon_upstream_url', ('lexicon', 'lexicon_upstream_mirror'): 'lexicon_upstream_mirror', ('lexicon', 'lexicon_upstream_force_mirror'): 'lexicon_upstream_force_mirror', ('lexicon', 'lexicon_upstream_auto_enable'): 'lexicon_upstream_auto_enable', ('lexicon', 'lexicon_upstream_update_hours'): 'lexicon_upstream_update_hours'}

    @filter.event_message_type(EventMessageType.GROUP_MESSAGE, desc="群消息审核入口：记录最近消息缓存，并按群开关自动审核关键词/词库/变体/模型/视觉")
    async def on_group_message(self, event: AstrMessageEvent):
        """AstrBot 群消息入口：只做薄转发，实际业务在 runtime 消息链路中。"""
        await self._impl_on_group_message(event)

    @filter.command_group('群管', desc='QQ官机群管理指令组')
    def qgm2_group(self):
        """QQ官机群管理指令组。"""
        return






    @qgm2_group.command('帮助', desc='查看 QQ官机群管理 指令帮助')
    @_traced_command('帮助')
    async def cmd_help(self, event: AstrMessageEvent):
        async for _item in self._impl_cmd_help(event):
            yield _item
    @qgm2_group.command('状态', desc='查看运行状态、群信息、数据修复或今日日报（子命令：群/群名/修复/日报/自检）')
    @_traced_command('状态')
    async def cmd_status(self, event: AstrMessageEvent):
        _args = self._event_subcmd_args(event, '状态')
        async for _item in self._impl_cmd_status(event, *_args):
            yield _item
    @qgm2_group.command('自检', desc='运行插件健康自检并输出各项检查结果')
    @_traced_command('自检')
    async def cmd_selfcheck(self, event: AstrMessageEvent):
        async for _item in self._impl_cmd_selfcheck(event):
            yield _item
    @staticmethod
    def _event_subcmd_args(event, subcmd: str) -> list[str]:
        """从消息文本解析子命令后的参数列表（避免把可变参数写进签名被 AstrBot 当作必填项）。"""
        raw = str(getattr(event, "message_str", "") or "").replace("\u3000", " ").strip()
        parts = raw.split()
        for i, tok in enumerate(parts):
            if tok == subcmd or tok.lstrip("/") == subcmd:
                return parts[i + 1:]
        return parts[2:] if len(parts) > 2 else []

    @qgm2_group.command('设置', desc='查看或修改全局设置（/群管 设置 [键 值]）')
    @_traced_command('设置')
    async def cmd_settings(self, event: AstrMessageEvent):
        args = self._event_subcmd_args(event, '设置')
        async for _item in self._impl_cmd_settings(event, *args):
            yield _item
    @qgm2_group.command('模板', desc='查看消息模板列表或指定模板内容')
    @_traced_command('模板')
    async def cmd_templates(self, event: AstrMessageEvent):
        async for _item in self._impl_cmd_templates(event, *self._event_subcmd_args(event, '模板')):
            yield _item
    @qgm2_group.command('模板设置', desc='修改全局/本群消息模板内容与作用域')
    @_traced_command('模板设置')
    async def cmd_template_set(self, event: AstrMessageEvent):
        args = self._event_subcmd_args(event, '模板设置')
        async for _item in self._impl_cmd_template_set(event, *args):
            yield _item









    @qgm2_group.command('审批', desc='查看/处理入群申请（列表|全部|通过|拒绝）')
    @_traced_command('审批')
    async def cmd_approval(self, event: AstrMessageEvent):
        args = self._event_subcmd_args(event, '审批')
        async for _item in self._impl_cmd_approval(event, *args):
            yield _item
    @qgm2_group.command('入群申请', desc='查看待处理入群申请（/群管 审批 别名）')
    @_traced_command('入群申请')
    async def cmd_join_requests(self, event: AstrMessageEvent):
        args = self._event_subcmd_args(event, '入群申请')
        async for _item in self._impl_cmd_approval(event, *args):
            yield _item
    @qgm2_group.command('通过', desc='通过指定成员的入群申请')
    @_traced_command('通过')
    async def cmd_approve(self, event: AstrMessageEvent, member_openid: str = ""):
        async for _item in self._impl_cmd_approve(event, member_openid):
            yield _item
    @qgm2_group.command('拒绝', desc='拒绝指定成员的入群申请')
    @_traced_command('拒绝')
    async def cmd_reject(self, event: AstrMessageEvent):
        args = self._event_subcmd_args(event, '拒绝')
        member_openid = args[0] if args else ""
        if member_openid.startswith('@'):
            _ms = self._extract_mentions(event)
            if _ms: member_openid = _ms[0]["id"]
        reason = args[1:]
        async for _item in self._impl_cmd_reject(event, member_openid, *reason):
            yield _item
    @qgm2_group.command('禁言', desc='禁言指定成员或查看本群禁言名单')
    @_traced_command('禁言')
    async def cmd_mute(self, event: AstrMessageEvent):
        """禁言命令：/群管 禁言 @成员 <时长> [理由]｜禁言 解除 ...｜禁言 名单。"""
        from .qgm2.core.common import parse_minutes as _pm
        args = self._event_subcmd_args(event, '禁言')
        if args and args[0] in {'解除', '解禁', 'unmute'}:
            _targets = [m['id'] for m in self._extract_mentions(event)]
            if not _targets: _targets = [x for x in args[1:] if x]
            if not _targets:
                async for _item in self._impl_cmd_unmute(event, ''):
                    yield _item
            for _t in _targets:
                async for _item in self._impl_cmd_unmute(event, _t):
                    yield _item
            return
        if args and args[0] in {'名单', '列表', 'list', '查'}:
            async for _item in self._impl_cmd_mute(event, '名单', 10, ''):
                yield _item
            return
        if not args:
            async for _item in self._impl_cmd_mute(event, '', 10, ''):
                yield _item
            return
        _target = args[0]; _rest = args[1:]
        _ms = self._extract_mentions(event)
        if str(_target).startswith('@') and _ms:
            _target = _ms[0]['id']  # 同时 @ 多人只处理第一个
        _mins = None; _reason_parts = []
        for tok in _rest:
            if _mins is None:
                _d = _pm(tok, -1)
                if _d is not None and _d > 0:
                    _mins = _d; continue
            _reason_parts.append(tok)
        _mins = 10 if _mins is None else _mins
        _reason = ' '.join(_reason_parts).strip()
        async for _item in self._impl_cmd_mute(event, _target, _mins, _reason):
            yield _item

    @staticmethod
    def _parse_mute_minutes(raw):
        from .qgm2.core.common import parse_minutes as _pm
        return _pm(raw, 10)
    @qgm2_group.command('解除', desc='解除指定成员的禁言')
    @_traced_command('解除')
    async def cmd_unmute(self, event: AstrMessageEvent):
        args = self._event_subcmd_args(event, '解除')
        targets = [m['id'] for m in self._extract_mentions(event)]
        if not targets: targets = [x for x in args if x]
        if not targets:
            async for _item in self._impl_cmd_unmute(event, ''):
                yield _item
            return
        for _t in targets:
            async for _item in self._impl_cmd_unmute(event, _t):
                yield _item
    @qgm2_group.command('撤回', desc='撤回当前群指定消息')
    @_traced_command('撤回')
    async def cmd_recall(self, event: AstrMessageEvent, message_id: str = ""):
        async for _item in self._impl_cmd_recall(event, message_id):
            yield _item
    @qgm2_group.command('踢人', desc='将指定成员移出本群')
    @_traced_command('踢人')
    async def cmd_kick(self, event: AstrMessageEvent):
        openids = self._event_subcmd_args(event, '踢人')
        async for _item in self._impl_cmd_kick(event, *openids):
            yield _item
    @qgm2_group.command('自动审批', desc='管理机器人级自动审批策略（列表/启用/停用/执行）')
    @_traced_command('自动审批')
    async def cmd_auto_approval(self, event: AstrMessageEvent):
        _args = self._event_subcmd_args(event, '自动审批')
        _action = _args[0] if _args else '列表'
        async for _item in self._impl_cmd_auto_approval(event, _action, *_args[1:]):
            yield _item
    @qgm2_group.command('成员', desc='管理本群成员档案（列表/查/改名/备注/删除/退群/清理/拉取）')
    @_traced_command('成员')
    async def cmd_members(self, event: AstrMessageEvent):
        _args = self._event_subcmd_args(event, '成员')
        _action = _args[0] if _args else '列表'
        async for _item in self._impl_cmd_members(event, _action, *_args[1:]):
            yield _item
    @qgm2_group.command('词库', desc='管理全局词库（列表/添加/详情/导出/启用/停用/重命名/应用/测试/删除）')
    @_traced_command('词库')
    async def cmd_lexicon(self, event: AstrMessageEvent):
        _args = self._event_subcmd_args(event, '词库')
        _action = _args[0] if _args else '列表'
        async for _item in self._impl_cmd_lexicon(event, _action, *_args[1:]):
            yield _item
    @qgm2_group.command('群规', desc='管理本群群规与套用群规模板')
    @_traced_command('群规')
    async def cmd_rules(self, event: AstrMessageEvent):
        _args = self._event_subcmd_args(event, '群规')
        _action = _args[0] if _args else "列表"
        _rest = _args[1:]
        async for _item in self._impl_cmd_rules(event, _action, *_rest):
            yield _item
    @qgm2_group.command('撤销', desc='撤销指定处罚记录并解除对应限制')
    @_traced_command('撤销')
    async def cmd_revoke_penalty(self, event: AstrMessageEvent):
        _args = self._event_subcmd_args(event, '撤销')
        async for _item in self._impl_cmd_revoke_penalty(event, *_args):
            yield _item
    @qgm2_group.command('备份', desc='创建、列出或恢复数据备份')
    @_traced_command('备份')
    async def cmd_backup(self, event: AstrMessageEvent):
        _args = self._event_subcmd_args(event, '备份')
        _action = _args[0] if _args else '创建'
        async for _item in self._impl_cmd_backup(event, _action, *(_args[1:])):
            yield _item
    @qgm2_group.command('模板发送', desc='向当前群发送指定消息模板进行测试')
    @_traced_command('模板发送')
    async def cmd_template_send(self, event: AstrMessageEvent):
        _args = self._event_subcmd_args(event, '模板发送')
        async for _item in self._impl_cmd_template_send(event, _args[0] if _args else ''):
            yield _item
    @qgm2_group.command('群信息', desc='查看当前群信息与机器人状态')
    @_traced_command('群信息')
    async def cmd_group_info(self, event: AstrMessageEvent):
        async for _item in self._impl_cmd_group_info(event):
            yield _item
    @qgm2_group.command('审核', desc='审核管理：状态/试跑开关/发送自我介绍/测试文本')
    @_traced_command('审核')
    async def cmd_audit(self, event: AstrMessageEvent):
        async for _item in self._impl_cmd_audit(event, *self._event_subcmd_args(event, '审核')):
            yield _item
    @qgm2_group.command('举报', desc='引用消息举报违规内容（支持文字、图片、语音、文件）')
    @_traced_command('举报')
    async def cmd_report(self, event: AstrMessageEvent):
        async for _item in self._impl_cmd_report(event, *self._event_subcmd_args(event, '举报')):
            yield _item
    @qgm2_group.command('记录', desc='查询判定/禁言/撤回/踢人记录、我的记录、详情与汇总')
    @_traced_command('记录')
    async def cmd_records(self, event: AstrMessageEvent):
        _args = self._event_subcmd_args(event, '记录')
        _action = _args[0] if _args else '判定'
        async for _item in self._impl_cmd_records(event, _action, *_args[1:]):
            yield _item
    @qgm2_group.command('申诉', desc='提交申诉或由管理员查看/通过/驳回申诉')
    @_traced_command('申诉')
    async def cmd_appeal(self, event: AstrMessageEvent):
        async for _item in self._impl_cmd_appeal(event, *self._event_subcmd_args(event, '申诉')):
            yield _item
    @qgm2_group.command('申诉列表', desc='查看当前群待处理申诉列表')
    @_traced_command('申诉列表')
    async def cmd_appeals_list(self, event: AstrMessageEvent):
        async for _item in self._impl_cmd_appeals_list(event):
            yield _item
    @qgm2_group.command('管理登记', desc='登记或取消本群审核提醒管理员名单')
    @_traced_command('管理登记')
    async def cmd_admin_register(self, event: AstrMessageEvent):
        async for _item in self._impl_cmd_admin_register(event, *self._event_subcmd_args(event, '管理登记')):
            yield _item
    @_button_action(desc='入群审批按钮回调：处理通过/拒绝按钮点击')
    async def on_qgm2_button(self, event: AstrMessageEvent):
        """QQ 内联按钮回调入口：保留装饰器注册，具体交互处理移交 runtime。"""
        async for _item in self._impl_on_qgm2_button(event):
            yield _item


