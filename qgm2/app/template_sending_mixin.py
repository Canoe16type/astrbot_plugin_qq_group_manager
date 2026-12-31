# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'main.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 2026-12-25 05:30:34 UTC (1798176634)

"""通知模板发送 mixin。

统一处理主动/被动消息、Markdown、本地/远程图片和发送失败降级。
注意：Markdown @ 用户使用 <qqbot-at-user id="openid" />，非 Markdown 模板
自动降级为“@昵称”，避免模板里裸露标签。"""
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
from ..core.templates import expand_message_modules, DEFAULT_TEMPLATES, render_variables, validate_template_fields, VAR_LABELS, CATEGORY_ORDER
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








class TemplateSendingMixin:
    """类 TemplateSendingMixin：template_sending_mixin 模块的数据/业务对象。"""
    async def _resolve_bot_name(self, platform_id: str) -> str:
        """通过 QQ GET /users/@me 获取当前机器人昵称，按平台实例缓存 6 小时；失败返回空串不阻塞。"""
        pid = str(platform_id or "").strip()
        if not pid: return ""
        cache = getattr(self, "_bot_name_cache", None)
        if cache is None:
            cache = {}; self._bot_name_cache = cache
        now = time.time()
        hit = cache.get(pid)
        if hit and now - float(hit[1]) < 21600:
            return str(hit[0] or "")
        try:
            client = get_qq_client(self.context, pid)
            if client is not None:
                data = await client.get_bot_info()
                if isinstance(data, dict):
                    name = str(data.get("username") or data.get("nickname") or data.get("name") or data.get("id") or "").strip()
                    if name:
                        cache[pid] = (name, now)
                        return name
        except Exception as exc:
            try: self._log("DEBUG", "template", f"bot_name fetch failed error={type(exc).__name__}")
            except Exception: pass
        return ""

    def _inject_member_vars(self, variables: dict, group_id: str, markdown: bool = False) -> dict:
        """补齐成员类模板变量：优先成员档案昵称；成员/成员昵称/user 默认统一为 @成员（Markdown 用官方 @ 标签）。"""
        out = dict(variables or {})
        uid = str(out.get("_uid") or out.get("member_openid") or out.get("target_id") or "").strip()
        if not uid:
            return out
        row = {}
        try:
            row = self.store.get_member(group_id, uid) or {}
        except Exception:
            row = {}
        def _bad_name(v: str) -> bool:
            t = str(v or "").strip()
            if not t: return True
            if t.startswith("…") or t.startswith("..."): return True
            if len(t) >= 8 and all(ch in "0123456789abcdefABCDEF" for ch in t): return True
            return False
        # 档案昵称优先（username → group_nickname）
        profile_name = ""
        for k in ("username", "group_nickname"):
            v = str(row.get(k) or "").strip()
            if v and not _bad_name(v): profile_name = v; break
        # 调用方显式传的昵称：不可用（短ID/openid）时丢弃
        explicit_name = ""
        for k in ("成员昵称", "username", "user"):
            v = str(out.get(k) or "").strip()
            if v and not _bad_name(v) and v != uid:
                explicit_name = v; break
        display_name = profile_name or explicit_name or "成员"
        if not out.get("avatar"):
            out["avatar"] = str(row.get("avatar") or out.get("member_avatar") or "")
        if not str(out.get("avatar") or "").startswith(("http://", "https://")):
            try:
                _pid = str(group_id).split("::", 1)[0]
                _impl = self.context.get_platform_inst(_pid) if hasattr(self.context, "get_platform_inst") else None
                _cfg = getattr(_impl, "config", None) or {}
                _appid = str(_cfg.get("appid") or "") if isinstance(_cfg, dict) else str(getattr(_cfg, "appid", "") or "")
                if _appid and uid:
                    out["avatar"] = f"https://q.qlogo.cn/qqapp/{_appid}/{uid}/640"
            except Exception:
                pass
        try:
            _at = _format_at(uid, display_name, markdown=bool(markdown))
        except Exception:
            _at = "@" + display_name
        out["at"] = _at; out["@成员"] = _at
        out["username"] = display_name
        # 默认值统一为 @成员；显式传入的有效昵称才保留
        for _k in ("user", "成员", "成员昵称"):
            _cur = str(out.get(_k) or "").strip()
            if not _cur or _bad_name(_cur) or _cur == uid:
                out[_k] = _at
            else:
                out[_k] = _cur if _cur.startswith("@") or _cur.startswith("<qqbot") else _at
        return out

    async def _with_bot_vars(self, variables: dict, platform_id: str = "", group_id: str = "") -> dict:
        """向模板变量注入当前机器人昵称（bot_name / 机器人昵称 / 机器人名称）。"""
        out = dict(variables or {})
        if out.get("bot_name") or out.get("机器人昵称") or out.get("机器人名称"):
            return out
        pid = str(platform_id or "")
        if not pid and group_id and "::" in str(group_id):
            pid = str(group_id).split("::", 1)[0]
        name = await self._resolve_bot_name(pid)
        if name:
            out["bot_name"] = name; out["机器人昵称"] = name; out["机器人名称"] = name
        return out

    def _group_display_name(self, group_id: str) -> str:
        """把规范群 ID（平台::openid）转换为展示群名：别名 → remote_name → 本群；过滤 ID/平台伪名。"""
        row = {}
        try:
            row = self.store.get_group(str(group_id)) or {} if self.store is not None else {}
        except Exception:
            row = {}
        pid = str(row.get("platform_id") or "")
        for key in ("alias", "remote_name"):
            v = str(row.get(key) or "").strip()
            if not v or v.lower() == "default" or "::" in v or v == pid:
                continue
            if len(v) >= 16 and all(ch in "0123456789abcdefABCDEF" for ch in v):
                continue  # 32 位 openid 伪群名
            return v[:120]
        return "本群"

    def _with_group_vars(self, variables: dict, group_id: str = "") -> dict:
        """统一注入 {群名}/{group} 为群展示名，避免把规范群 ID 填进模板。"""
        out = dict(variables or {})
        gid = str(group_id or out.get("_group_id") or "")
        if not gid:
            # 若调用方只给了 group 且是规范 ID，也用它反查
            gv = str(out.get("group") or "")
            if "::" in gv: gid = gv
        cur = str(out.get("group") or "").strip()
        cur_bad = (not cur) or ("::" in cur) or (cur == gid) or (len(cur) >= 16 and all(ch in "0123456789abcdefABCDEF" for ch in cur))
        if gid and cur_bad:
            gname = self._group_display_name(gid)
            out["group"] = gname
        elif not cur and not gid:
            out["group"] = "本群"
        # 中文变量始终与最终展示群名一致
        out["群名"] = out.get("group") or "本群"
        return out

    async def _event_send_template(self, group_id: str, platform_id: str, key: str, variables: dict, *, keyboard=None, event_id: str = "", suffix: str = ""):
        """中文说明：从事件触发模板发送：先渲染、再按类型发送，失败时按原类型安全降级。"""
        if platform_id:
            _raw_g = str(group_id).split("::", 1)[-1] if group_id else ""
            _umo = f"{platform_id}:GroupMessage:{_raw_g}" if _raw_g else ""
            if not self._is_plugin_allowed_for_platform(platform_id, _umo):
                return False
        try:
            variables = await self._with_bot_vars(variables, platform_id, group_id)
            variables = self._with_group_vars(variables, group_id)
            tpl = self.store.resolve_template(key, group_id)
            _is_md = str(tpl.get("type") or "text") == "markdown"
            if suffix: _is_md = True
            variables = self._inject_member_vars(variables, group_id, markdown=_is_md)
            text = expand_message_modules(tpl.get("content", ""), variables or {}, markdown=_is_md)
            text = render_variables(text, variables or {})
            if suffix: text = (text + "\n" + suffix).strip()
            kind = str(tpl.get("type") or "text")
            client = get_qq_client(self.context, platform_id)
            if client is None: return False
            if not self.rate_limiter.allow_active(group_id, 1): return False
            if kind == "image":
                try:
                    await self._send_template_media(client, group_id, tpl.get("image") or {}, variables or {},
                                                  content=text, event_id=event_id)
                    _b, _g = self._scope_parts(group_id)
                    self._ctx_log("INFO", "template", "image_send", bot=_b, group=_g, result="ok", actor="系统", content=f"发送图片模板 {key}，文本内容：{str(text or '（仅图片）')[:180]}", detail=f"key={key}")
                    return True
                except Exception as exc:
                    _b, _g = self._scope_parts(group_id)
                    self._ctx_log("WARN", "template", "image_fallback", bot=_b, group=_g, result="fallback",
                                  actor="系统", content=f"图片模板 {key} 发送失败，已降级文本：{str(exc)[:160]}",
                                  detail=f"key={key} error={type(exc).__name__}: {str(exc)[:120]}")
                    if not text.strip():
                        return False
            if not text.strip(): return False
            if kind == "markdown":
                try:
                    await client.send_group_message(group_id, text, event_id=event_id, markdown=True)
                    _b, _g = self._scope_parts(group_id)
                    self._ctx_log("INFO", "template", "markdown_send", bot=_b, group=_g, result="ok", actor="系统", content=f"发送 Markdown 模板 {key}：{str(text or '')[:180]}", detail=f"key={key}")
                    return True
                except Exception:
                    pass
            try:
                if keyboard:
                    await client.send_group_message(group_id, text, event_id=event_id, keyboard=keyboard, markdown=True)
                else:
                    await client.send_group_message(group_id, text, event_id=event_id)
            except Exception:
                await client.send_group_message(group_id, text)
            _b, _g = self._scope_parts(group_id)
            self._ctx_log("INFO", "template", "send", bot=_b, group=_g, result="ok", actor="系统", content=f"发送模板 {key}：{str(text or '')[:180]}", detail=f"key={key}")
            return True
        except Exception as exc:
            _b, _g = self._scope_parts(group_id)
            self._ctx_log("WARN", "template", "send", bot=_b, group=_g, result="failed", detail=f"key={key} error={type(exc).__name__}")
            return False
    async def _send_client_template(self, client, group_id: str, key: str, variables: dict) -> bool:
        """中文说明：直接通过 QQ API 客户端发送模板（文本/Markdown/媒体）。"""
        try:
            if not self.rate_limiter.allow_active(group_id, 1):
                _b,_g=self._scope_parts(group_id); self._ctx_log("WARN", "message", "active_send", bot=_b, group=_g, result="rate_limited", detail="active_limit_exceeded")
                return False
            variables = await self._with_bot_vars(variables, "", group_id)
            variables = self._with_group_vars(variables, group_id)
            row = self.store.resolve_template(key, group_id)
            _is_md = str(row.get("type") or "text") == "markdown"
            variables = self._inject_member_vars(variables, group_id, markdown=_is_md)
            text = expand_message_modules(row.get("content", ""), variables, markdown=_is_md)
            text = render_variables(text, variables)
            kind = str(row.get("type") or "text")
            if kind == "image":
                try:
                    await self._send_template_media(client, group_id, row.get("image") or {}, variables, content=text)
                    return True
                except Exception as exc:
                    _b, _g = self._scope_parts(group_id)
                    self._ctx_log("WARN", "template", "image_fallback", bot=_b, group=_g, result="fallback",
                                  detail=f"key={key} error={type(exc).__name__}: {str(exc)[:120]}")
                    if not text.strip():
                        return False
            if kind == "markdown":
                try:
                    await client.send_group_message(group_id, text, markdown=True)
                    return True
                except Exception:
                    pass
            await client.send_group_message(group_id, text)
            _b, _g = self._scope_parts(group_id)
            self._ctx_log("INFO", "template", "send", bot=_b, group=_g, result="ok", actor="系统",
                          content=f"主动发送模板 {key}：{str(text or '')[:180]}", detail=f"key={key}")
            return True
        except Exception as exc:
            _b,_g=self._scope_parts(group_id); self._ctx_log("WARN", "message", "active_send", bot=_b, group=_g, result="failed", actor="系统", content=f"主动发送模板 {key} 失败：{type(exc).__name__}: {str(exc)[:120]}", detail=f"key={key} error={type(exc).__name__}")
            return False
    async def _send_chain(self, event: AstrMessageEvent, chain: MessageChain) -> None:
        """中文说明：把模板内容包装为 AstrBot 消息链并发送。"""
        group_id = self._event_gid(event)
        msg_id = str(getattr(getattr(event, 'message_obj', None), 'message_id', '') or '')
        if not self.rate_limiter.allow_passive(group_id, msg_id, 1):
            raise RuntimeError('passive message limit exceeded')
        else:
            await event.send(chain)
    async def _resolve_template_image(self, image: dict, variables: dict, umo: str = "", as_url: bool = False) -> str:
        """中文说明：解析模板图片资源（本地/远程/HTML 渲染），返回可发送媒体。

        HTML 源码需要 AstrBot html_render / T2I 服务：传入真实 umo 以读取该会话绑定的 t2i_endpoint，
        并强制超时（默认 8 秒），避免没有渲染服务时消息发送无限卡死，失败后由调用方降级文本。
        """
        image = image or {}
        source = str(image.get('source') or 'url')
        if source == 'html':
            raw_html = render_variables(str(image.get('html') or ''), variables or {})
            if not raw_html.strip():
                raise ValueError('HTML 内容不能为空')
            else:
                if not hasattr(self, 'html_render'):
                    raise RuntimeError('HTML 渲染服务不可用')
                else:
                    timeout = float(getattr(self, '_html_render_timeout', 8.0) or 8.0)
                    try:
                        try:
                            _render_coro = self.html_render(raw_html, {}, return_url=bool(as_url), umo=(umo or None))
                        except TypeError:
                            # AstrBot 4.26~4.28 的 html_render 可能没有 umo 参数
                            _render_coro = self.html_render(raw_html, {}, return_url=bool(as_url))
                        src = str(await asyncio.wait_for(_render_coro, timeout=timeout))
                    except asyncio.TimeoutError:
                        raise RuntimeError(f'HTML 渲染超时（{timeout:g} 秒），可能未配置可用的 T2I/html_render 服务')
                    if not src:
                        raise RuntimeError('HTML 渲染未返回图片')
                    else:
                        return src
        else:
            if source == 'local':
                rel = str(image.get('path') or '').strip()
                if not rel:
                    raise ValueError('本地图片路径不能为空')
                else:
                    p = Path(rel).expanduser()
                    if not p.is_absolute():
                        base = (Path(self.data_dir) / 'templates').resolve()
                        p = (base / rel).resolve()
                        try:
                            p.relative_to(base)
                        except ValueError:
                            raise ValueError('相对路径不允许跳出模板目录')
                    if not p.is_file():
                        raise FileNotFoundError(f'本地图片不存在：{p.name}')
                    else:
                        if p.suffix.lower() not in {'.jpg', '.webp', '.gif', '.bmp', '.jpeg', '.png'}:
                            raise ValueError('不支持的图片格式')
                        else:
                            return str(p)
            else:
                url = str(image.get('url') or '').strip()
                if not url:
                    raise ValueError('图片链接不能为空')
                else:
                    if not url.lower().startswith(('http://', 'https://')):
                        raise ValueError('图片链接仅支持 http/https')
                    else:
                        return url
    async def _send_template_media(self, client, group_id: str, image: dict, variables: dict, *,
                                   content: str = "", event_id: str = "", msg_id: str = "",
                                   umo: str = "", keyboard: dict | None = None) -> None:
        """中文说明：发送图片模板；有正文且图片可公网访问时优先合并为 markdown 图文消息，否则上传后发媒体+content 单条消息。"""
        content = str(content or "")
        src = None
        # 1) 正文非空且图片可公网访问 → 尝试 QQ markdown 图文混排（msg_type=2）
        if content.strip():
            src_kind = str(image.get("source") or "url")
            md_url = ""
            if src_kind == "url":
                u = str(image.get("url") or "").strip()
                if u.startswith(("http://", "https://")): md_url = u
            elif src_kind == "html":
                try:
                    _maybe_url = await self._resolve_template_image(image, variables or {}, umo or "", as_url=True)
                    if _maybe_url and str(_maybe_url).startswith(("http://", "https://")):
                        md_url = str(_maybe_url)
                    else:
                        src = _maybe_url  # 本地渲染结果缓存，避免再渲染一次
                except Exception:
                    src = None
            if md_url:
                # QQ markdown 限制长度；正文保留 markdown 语法
                md_body = f"![图片]({md_url})\n\n{content}".strip()[:4000]
                try:
                    await client.send_group_message(group_id, md_body, markdown=True, keyboard=keyboard, event_id=event_id, msg_id=msg_id)
                    self._ctx_log("INFO", "template", "markdown_send", result="ok",
                                  detail=f"merged=true markdown=true chars={len(md_body)}")
                    return True
                except Exception as exc:
                    self._ctx_log("WARN", "template", "markdown_failed", result="fallback",
                                  detail=f"error={type(exc).__name__}: {str(exc)[:120]}; fallback=media+content")
        # 2) 回退：上传图片并作为 QQ msg_type=7 媒体消息发送，content 在同一条消息中携带
        _bio, _gio = self._scope_parts(group_id)
        _umo = umo or (f"{_bio}:GroupMessage:{_gio}" if _bio and _gio else "")
        if src is None:
            src = await self._resolve_template_image(image, variables or {}, _umo)
        if str(src).startswith(("http://", "https://")):
            up = await client.upload_group_file(group_id, file_type=1, url=str(src), file_name="image")
        else:
            fp = Path(str(src))
            data = fp.read_bytes()
            if len(data) > 6291456:
                raise ValueError("图片超过 6MB 限制")
            up = await client.upload_group_file(group_id, file_type=1, file_data=base64.b64encode(data).decode(), file_name=fp.name)
        info = str((up or {}).get("file_info") or (up or {}).get("file_uuid") or "")
        if not info:
            raise RuntimeError("上传图片未返回 file_info")
        await client.send_group_media(group_id, info, content=content, event_id=event_id, msg_id=msg_id)
        return True

    async def send_template(self, event: AstrMessageEvent, key: str, variables: dict | None=None) -> str:
        """Send a resolved template as text/markdown/image with graceful fallback."""
        if self.store is None:
            raise RuntimeError('storage unavailable')
        else:
            group_id = self._event_gid(event)
            variables = await self._with_bot_vars(variables, str(getattr(event, 'platform_id', '') or (event.get_platform_id() if hasattr(event, 'get_platform_id') else '') or ''), group_id)
            variables = self._with_group_vars(variables, group_id)
            row = self.store.resolve_template(key, group_id)
            _is_md = str(row.get('type') or 'text') == 'markdown'
            variables = self._inject_member_vars(variables, group_id, markdown=_is_md)
            content = expand_message_modules(row.get('content', ''), variables or {}, markdown=_is_md)
            content = render_variables(content, variables or {})
            kind = row.get('type', 'text')
            # 按 QQ 官方新格式统一 @：Markdown 用 <qqbot-at-user id="openid" />；
            # 文本消息里这种标签不会渲染，所以统一降级成“@昵称”。
            if kind == "markdown":
                content = re.sub(r"<@!?([^>\s]+)>", lambda m: f'<qqbot-at-user id="{m.group(1)}" />', content)
            else:
                _plain_name = str((variables or {}).get("user") or (variables or {}).get("成员") or (variables or {}).get("用户名") or "成员")
                content = re.sub(r'<qqbot-at-user\s+id="[^"]*"\s*/>|<@!?[^>\s]+>', "@" + _plain_name.lstrip("@"), content)
            image = row.get('image') or {}
            if kind == 'image':
                try:
                    # 图片模板带正文时合并为同一条图文消息（QQ msg_type=7 + content），不再拆成图片+文本两条
                    _pid = str(getattr(event, 'platform_id', None) or (event.get_platform_id() if hasattr(event, 'get_platform_id') else '') or '')
                    _client = get_qq_client(self.context, _pid) if _pid else None
                    _mid = str(getattr(getattr(event, 'message_obj', None), 'message_id', '') or '')
                    if _client is not None:
                        await self._send_template_media(_client, group_id, image, variables or {}, content=content, msg_id=_mid, umo=str(getattr(event, 'unified_msg_origin', '') or ''))
                    else:
                        img_src = await self._resolve_template_image(image, variables or {}, str(getattr(event, 'unified_msg_origin', '') or ''))
                        chain = MessageChain([Image(file=img_src)])
                        if content:
                            chain.chain.append(Plain(content))
                        await self._send_chain(event, chain)
                    _tb, _tg = self._scope_parts(group_id)
                    self._ctx_log('INFO', 'template', 'image_send', bot=_tb, group=_tg, result='ok', detail=f"key={key} source={image.get('source') or 'url'} merged={str(bool(content)).lower()}")
                except Exception as exc:
                    _tb, _tg = self._scope_parts(group_id)
                    self._ctx_log('WARN', 'template', 'image_fallback', bot=_tb, group=_tg, result='fallback',
                                  actor='系统', content=f'图片模板 {key} 发送失败，已降级文本：{str(exc)[:160]}',
                                  detail=f'key={key} error={type(exc).__name__}: {str(exc)[:120]}')
                    kind = 'markdown' if content else 'text'
                else:
                    return 'image'
            if kind == 'markdown':
                try:
                    _c = MessageChain([Plain(content)])
                    _c.use_markdown(True)
                    await self._send_chain(event, _c)
                except Exception as exc:
                    _tb, _tg = self._scope_parts(group_id)
                    self._ctx_log('WARN', 'template', 'markdown_fallback', bot=_tb, group=_tg, result='fallback', detail=f'key={key} error={type(exc).__name__}')
                else:
                    return 'markdown'
            _c = MessageChain([Plain(content)])
            _c.use_markdown(False)
            await self._send_chain(event, _c)
            return 'text'
