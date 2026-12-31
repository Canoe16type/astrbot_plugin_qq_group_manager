"""Web API 实现（被 web/routes.py 注册）。

这一层只负责：参数读取、调用 storage/runtime 能力、返回统一 JSON/文件响应。
所有写接口都依赖路由层与业务层的管理员校验；接口契约见 docs/WEB_API_CONTRACT.md。"""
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
from astrbot.api.star import Context, Star, StarTools
from astrbot.api.web import json_response, stream_response, file_response
from astrbot.api.web import request as _astrbot_request
import sys as _sys


class _RequestProxy:
    """Resolve request from the plugin main module when tests/host patch it."""
    def _target(self):
        """中文说明：测试/宿主环境可能替换 main.request，这里动态取当前 request 对象。"""
        mod = _sys.modules.get("astrbot_plugin_qq_group_manager.main")
        return getattr(mod, "request", None) or _astrbot_request
    def __getattr__(self, name):
        """中文说明：把未显式实现的属性访问转发给当前 request 对象。"""
        return getattr(self._target(), name)


request = _RequestProxy()
from ...core.selfcheck import run_selfcheck, run_repair
from ...core.storage import SQLiteStore, StorageUnavailable
from ...adapters.astrbot.platforms import get_qq_client
from ...adapters.astrbot.qq_api import QQAPIError
from ...core.lexicon import seed_builtin_lexicons, lexicon_item_count, parse_lexicon_document, canonical_lexicon_json
from ...core.settings import validate_group_settings, validate_global_settings, GROUP_DEFAULTS
from ...core.scope import make_scope, split_scope
from ...core.backup import backup_sqlite, list_backups, restore_sqlite, prune_backups, delete_backup, import_backup, backup_file_path, MAX_IMPORT_BYTES
from ...core.templates import DEFAULT_TEMPLATES, render_variables, validate_template_fields, VAR_LABELS, CATEGORY_ORDER, VAR_HINTS, expand_message_modules
from ...core import rule_templates
from ...core import categories
from ...core.common import (
    extract_group_owner,
    PLUGIN_ROOT, PLUGIN_NAME, PLUGIN_VERSION, L_ACTION_CN, _split_id_tokens, _to_rfc3339,
    _parse_json_loose, _format_at, _format_verify_info, _format_selfcheck,
    short_openid,
)
from ...core.day_log import DailyFileLogger
from ...core.media_download import download_media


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


class WebAPIHandlers:
    """类 WebAPIHandlers：web_handlers 模块的数据/业务对象。"""
    async def web_stats_model(self):
        """中文说明：QGM2-模型与缓存统计"""
        if self.store is None:
            return json_response({"ok": False, "error": {"code": "SQLITE_UNAVAILABLE", "message": "当前为维护模式"}})
        try:
            with self.store._connect() as conn:
                row = conn.execute(
                    "SELECT COUNT(*) total, "
                    "SUM(CASE WHEN total_tokens>0 THEN 1 ELSE 0 END) model_calls, "
                    "SUM(prompt_tokens) prompt, SUM(completion_tokens) completion, "
                    "SUM(total_tokens) total_tokens, SUM(cached_tokens) cached, "
                    "SUM(CASE WHEN source LIKE '%model%' AND result='violation' THEN 1 ELSE 0 END) model_violations, "
                    "SUM(CASE WHEN source LIKE '%model%' AND result='normal' THEN 1 ELSE 0 END) model_normal, "
                    "AVG(CASE WHEN confidence>0 THEN confidence END) avg_confidence "
                    "FROM verdicts").fetchone()
            d = dict(row) if row else {}
            prompt_t = int(d.get("prompt") or 0); cached_t = int(d.get("cached") or 0)
            verdicts = {"total": int(d.get("total") or 0), "model_calls": int(d.get("model_calls") or 0),
                        "model_violations": int(d.get("model_violations") or 0), "model_normal": int(d.get("model_normal") or 0),
                        "prompt_tokens": prompt_t, "completion_tokens": int(d.get("completion") or 0),
                        "total_tokens": int(d.get("total_tokens") or 0), "cached_tokens": cached_t,
                        "cache_token_rate": round(cached_t * 100.0 / prompt_t, 1) if prompt_t else 0,
                        "avg_confidence": round(float(d.get("avg_confidence") or 0), 3)}
        except Exception as exc:
            verdicts = {"error": type(exc).__name__}
        cache_stats = self.moderation.cache.stats() if self.moderation else {}
        runtime = dict(getattr(self, "_model_metrics", {}) or {})
        return json_response({"ok": True, "verdicts": verdicts, "cache": cache_stats,
                              "runtime": runtime, "token_usage": verdicts})
    async def web_status(self):
        """中文说明：QGM2-状态"""
        return json_response(self._status_payload())
    async def web_selfcheck(self):
        """中文说明：QGM2-自检"""
        return json_response({'ok': True, 'checks': run_selfcheck(self.store, self.data_dir)})
    async def web_providers_get(self):
        """List AstrBot-configured providers for model dropdowns in the console."""
        def _norm(providers):
            out = []
            seen = set()
            for p in providers or []:
                try:
                    meta = p.meta()
                    pid = str(getattr(meta, 'id', '') or getattr(p, 'provider_config', {}).get('id', '') or '').strip()
                    model = str(getattr(meta, 'model', '') or getattr(p, 'get_model', lambda: '')() or '')
                    ptype = str(getattr(meta, 'type', '') or '')
                except Exception:
                    cfg = getattr(p, 'provider_config', {}) or {}
                    pid = str(cfg.get('id') or cfg.get('name') or '').strip()
                    model = str(cfg.get('model') or cfg.get('model_name') or '')
                    ptype = str(cfg.get('type') or '')
                if not pid or pid in seen:
                    continue
                else:
                    seen.add(pid)
                    out.append({'id': pid, 'model': model, 'type': ptype, 'label': pid + (f'（{model}）' if model else '')})
            out.sort(key=lambda x: x['id'])
            return out
        try:
            ctx = self.context
            chat = _norm(ctx.get_all_providers() if ctx and hasattr(ctx, 'get_all_providers') else [])
            stt = _norm(ctx.get_all_stt_providers() if ctx and hasattr(ctx, 'get_all_stt_providers') else [])
            tts = _norm(ctx.get_all_tts_providers() if ctx and hasattr(ctx, 'get_all_tts_providers') else [])
        except Exception:
            chat = stt = tts = []
        # 同时提供前端使用的 providers/stt_providers 与旧键 chat/stt/tts；vision_models 保留旧前端兼容（聊天模型）
        return json_response({'ok': True, 'providers': chat, 'stt_providers': stt, 'vision_models': chat,
                              'chat': chat, 'stt': stt, 'tts': tts})
    async def web_ui_state_get(self):
        """中文说明：QGM2-读取界面UI状态"""
        if self.store is None:
            return json_response({"ok": True, "theme": "", "fx": "", "group": ""})
        return json_response({"ok": True, "theme": self.store.get_meta("ui_theme", ""),
                              "fx": self.store.get_meta("ui_fx", ""), "group": self.store.get_meta("ui_group", "")})
    async def web_ui_state_set(self):
        """中文说明：QGM2-保存界面UI状态"""
        if self.store is None:
            return json_response({"ok": False, "error": {"code": "SQLITE_UNAVAILABLE", "message": "当前为维护模式"}})
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return json_response({"ok": False, "error": {"code": "VALIDATION_FAILED", "message": "请求体必须是对象"}})
        for key, meta_key in (("theme", "ui_theme"), ("fx", "ui_fx"), ("group", "ui_group")):
            if key in payload:
                self.store.set_meta(meta_key, str(payload.get(key) or "")[:200])
        return json_response({"ok": True})
    async def web_settings_get(self):
        """中文说明：QGM2-读取设置"""
        return json_response({'ok': True, 'settings': self._settings()})
    async def web_settings_set(self):
        """中文说明：QGM2-保存设置"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                changed = {}
                try:
                    changed = validate_global_settings(payload)
                    for key, value in changed.items():
                        self.store.set_setting(key, value)
                    self.store.audit('INFO', 'web/settings', f"update keys={','.join(sorted(changed))}")
                    return json_response({'ok': True, 'settings': self._settings()})
                except Exception as exc:
                    logger.warning(f'[群管] 保存设置失败：{type(exc).__name__}')
                    return json_response({'ok': False, 'error': {'code': 'INTERNAL_ERROR', 'message': '保存失败'}})
    async def web_templates_get(self):
        """中文说明：QGM2-模板列表"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            group_id = str(_query_arg('group_id') or '')
            key = str(_query_arg('key') or '')
            if key:
                try:
                    return json_response({'ok': True, 'template': self.store.resolve_template(key, group_id)})
                except KeyError:
                    return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '未知模板键'}})
            else:
                return json_response({'ok': True, 'templates': self.store.list_templates(group_id), 'variable_map': VAR_LABELS, 'variable_hints': VAR_HINTS, 'category_order': CATEGORY_ORDER})
    async def web_templates_set(self):
        """中文说明：QGM2-保存模板"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                scope = str(payload.get('scope') or 'global')
                group_id = str(payload.get('group_id') or '')
                key = str(payload.get('key') or '')
                kind = str(payload.get('type') or 'text')
                content = str(payload.get('content') or '')
                image = payload.get('image') if isinstance(payload.get('image'), dict) else None
                try:
                    row = self.store.set_template(scope, key, kind, content, image, group_id)
                    self.store.audit('INFO', 'web/templates', f'set {scope} {key} type={kind}')
                    return json_response({'ok': True, 'template': row})
                except KeyError:
                    return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '未知模板键'}})
                except Exception as exc:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:120]}})
    async def web_groups_get(self):
        """中文说明：QGM2-群列表"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            rows = self.store.list_groups()
            merged = {}
            for g in rows:
                gid = str(g.get('group_id') or '')
                pid = str(g.get('platform_id') or '')
                raw = str(g.get('raw_group_id') or (gid.split('::', 1)[1] if '::' in gid else gid))
                key = (pid, raw)
                cur = merged.get(key)
                if cur is None:
                    merged[key] = dict(g)
                else:
                    cur_canon = '::' in str(cur.get('group_id') or '')
                    new_canon = '::' in gid
                    if new_canon and (not cur_canon):
                        keep, drop = (dict(g), cur)
                    else:
                        keep, drop = (cur, g)
                    if not keep.get('alias') and drop.get('alias'):
                            keep['alias'] = drop['alias']
                    if not keep.get('remote_name') and drop.get('remote_name'):
                            keep['remote_name'] = drop['remote_name']
                    merged[key] = keep
            groups = list(merged.values())
            # 列表拉取时顺手触发缺失群名的懒加载（只拉一次并写库，不阻塞接口）
            try:
                for g in groups:
                    if not str(g.get('remote_name') or '').strip():
                        self._ensure_group_name(str(g.get('group_id') or ''))
            except Exception:
                pass
            return json_response({'ok': True, 'groups': groups})
    async def web_group_settings_get(self):
        """中文说明：QGM2-群设置读取"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            group_id = str(_query_arg('group_id') or '').strip()
            if not group_id:
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
            else:
                stored = self.store.all_group_settings(group_id)
                merged = dict(GROUP_DEFAULTS)
                merged.update(stored)
                return json_response({'ok': True, 'group_id': group_id, 'settings': merged, 'stored_count': len(stored)})
    async def web_group_settings_set(self):
        """中文说明：QGM2-群设置保存"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                group_id = str(payload.get('group_id') or '').strip()
                settings = payload.get('settings')
                if not group_id or not isinstance(settings, dict):
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/settings 必填'}})
                else:
                    try:
                        clean = validate_group_settings(settings)
                        for key, value in clean.items():
                            self.store.set_group_setting(group_id, str(key), value)
                        self.store.audit('INFO', 'web/group_settings', f"update group={group_id[:8]} keys={','.join(sorted(settings))[:160]}")
                        return json_response({'ok': True, 'group_id': group_id, 'settings': self.store.all_group_settings(group_id)})
                    except Exception as exc:
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:120]}})
    async def web_moderation_test(self):
        """综合审核测试（仅模拟判定，不执行处罚/不写判定记录）：支持文本、图片、语音、文件与前科次数模拟。"""
        if self.store is None:
            return json_response({"ok": False, "error": {"code": "SQLITE_UNAVAILABLE", "message": "当前为维护模式"}})
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return json_response({"ok": False, "error": {"code": "VALIDATION_FAILED", "message": "请求体必须是对象"}})
        group_id = str(payload.get("group_id") or "").strip()
        text = str(payload.get("text") or "")[:20000]
        if not group_id:
            return json_response({"ok": False, "error": {"code": "VALIDATION_FAILED", "message": "group_id 无效"}})
        cfg = self.store.all_group_settings(group_id)
        prior_offenses = max(0, min(10000, int(payload.get("prior_offenses") or 0)))
        # 收集多模态输入（上传内容使用 data URL / 临时文件，不落库）
        uploaded_images = payload.get("images") if isinstance(payload.get("images"), list) else []
        image_urls_in = payload.get("image_urls") if isinstance(payload.get("image_urls"), list) else []
        img_srcs = [str(u) for u in image_urls_in if str(u or "").strip()]
        for it in uploaded_images[:4]:
            if isinstance(it, str) and it.strip(): img_srcs.append(it.strip())
            elif isinstance(it, dict):
                data = str(it.get("data") or it.get("base64") or "")
                if data.startswith("data:"): img_srcs.append(data)
                elif data:
                    mime = str(it.get("mime") or "image/png")
                    img_srcs.append(f"data:{mime};base64,{data}")
        img_srcs = img_srcs[:4]
        file_input = payload.get("file") if isinstance(payload.get("file"), dict) else None
        audio_input = payload.get("audio") if isinstance(payload.get("audio"), dict) else None
        vision_enabled = bool(cfg.get("enable_vision", False))
        file_enabled = bool(cfg.get("enable_file_text", False))
        voice_enabled = bool(cfg.get("enable_voice_text", False))
        dims = {"vision": {"state": "na", "detail": "未提供图片"}, "file": {"state": "na", "detail": "未提供文件"}, "voice": {"state": "na", "detail": "未提供语音"}}
        file_text = ""; voice_text = ""; vision_out = None; vision_error = ""
        # 文件文本解析（本地解析上传内容，不保存）
        if file_input and (file_input.get("data") or file_input.get("base64")):
            if not file_enabled:
                dims["file"] = {"state": "off", "detail": "本群未启用文件文本解析"}
            else:
                try:
                    import base64 as _b64
                    from ...core.media_ingest import extract_file_text
                    raw_name = str(file_input.get("name") or "test.txt")
                    raw = _b64.b64decode(str(file_input.get("data") or file_input.get("base64") or ""))
                    file_text = str(extract_file_text(raw_name, raw, max_bytes=min(5 * 1024 * 1024, max(1024, int(cfg.get("file_max_mb") or 5) * 1024 * 1024))) or "").strip()
                    dims["file"] = {"state": ("on" if file_text else "miss"), "detail": (f"已提取 {len(file_text)} 字并纳入审核" if file_text else "文件已解析但未提取到文本")}
                except Exception as exc:
                    dims["file"] = {"state": "error", "detail": f"文件解析失败：{type(exc).__name__}: {str(exc)[:80]}"}
        # 语音转写（上传语音写临时文件调用 STT，用后即删）
        if audio_input and (audio_input.get("data") or audio_input.get("base64")):
            if not voice_enabled:
                dims["voice"] = {"state": "off", "detail": "本群未启用语音转写"}
            else:
                tmp = None
                try:
                    import base64 as _b64, tempfile, os as _os
                    raw = _b64.b64decode(str(audio_input.get("data") or audio_input.get("base64") or ""))
                    suf = "." + (str(audio_input.get("name") or "a.wav").rsplit(".", 1)[-1] or "wav")[:5]
                    fd, tmp = tempfile.mkstemp(prefix="qgm_test_audio_", suffix=suf); _os.close(fd)
                    Path(tmp).write_bytes(raw)
                    voice_text = str(await self._stt_transcribe(tmp) or "").strip()
                    dims["voice"] = {"state": ("on" if voice_text else "miss"), "detail": (f"转写：{voice_text[:100]}" if voice_text else "语音转写未返回文本（检查 STT 模型/时长限制）")}
                except Exception as exc:
                    dims["voice"] = {"state": "error", "detail": f"语音转写失败：{type(exc).__name__}: {str(exc)[:80]}"}
                finally:
                    try:
                        if tmp and Path(tmp).exists(): Path(tmp).unlink()
                    except Exception: pass
        # 图片视觉审核
        if img_srcs:
            if not vision_enabled:
                dims["vision"] = {"state": "off", "detail": "本群未启用图片视觉审核"}
            else:
                try:
                    vision_out = await self._vision_review(group_id, img_srcs, cfg)
                    if vision_out is not None:
                        dims["vision"] = {"state": ("hit" if vision_out.get("result") == "violation" else "miss"),
                                          "detail": f"{vision_out.get('result')}：{vision_out.get('reason') or ''}"[:180]}
                    else:
                        vision_error = "视觉模型未返回有效结果（检查视觉模型/图片数据 URL 支持/超时）"
                        dims["vision"] = {"state": "error", "detail": vision_error}
                except Exception as exc:
                    vision_error = f"{type(exc).__name__}: {str(exc)[:100]}"
                    dims["vision"] = {"state": "error", "detail": vision_error}
        # 合并所有可审核文本
        combined_parts = [t for t in (text.strip(), file_text, voice_text) if t]
        combined_text = "\n".join(combined_parts).strip()
        if not combined_text and not img_srcs:
            return json_response({"ok": False, "error": {"code": "VALIDATION_FAILED", "message": "请提供测试文本，或上传图片/语音/文件"}})
        keywords = payload.get("keywords") if isinstance(payload.get("keywords"), list) else []
        if self.lexicons:
            for kw in self.lexicons.keywords_for_group(group_id):
                if kw not in keywords: keywords.append(kw)
        patterns = self.lexicons.patterns_for_group(group_id) if self.lexicons else []
        result = {"result": "normal", "source": "", "matched": [], "reason": "未提供文本内容"}
        model_called = False; model_error = ""
        if combined_text:
            result = self.moderation.evaluate(
                group_id, combined_text, [str(k) for k in keywords], patterns=patterns,
                enable_keyword=bool(cfg.get("enable_keyword", True)),
                enable_model=bool(cfg.get("enable_model", False)),
            )
            if result.get("result") == "needs_model" and bool(cfg.get("enable_model", False)):
                try:
                    # 审核测试属于人工复核：必须绕过模型缓存，真实调用模型并记录 token
                    out = await self._call_moderation_model(group_id, combined_text, cfg, result, use_cache=False)
                    model_called = True
                    result = {**result, "result": out.get("result"), "source": "model",
                              "reason": str(out.get("reason") or ""), "matched": [],
                              "cache_hit": bool(out.get("cache_hit") or out.get("model_cache_hit")),
                              "model_cache_hit": bool(out.get("model_cache_hit"))}
                    for k in ("category_code", "category_label", "category_desc", "category_public",
                              "severity", "severity_label", "confidence",
                              "prompt_tokens", "completion_tokens", "total_tokens", "cached_tokens", "model", "latency_ms"):
                        if k in out: result[k] = out[k]
                except Exception as exc:
                    model_error = f"{type(exc).__name__}: {str(exc)[:120]}"
                    result = {**result, "reason": model_error}
            elif result.get("result") == "needs_model":
                result = {**result, "reason": result.get("reason") or "模型审核未开启"}
            variant_hit = False
            if (result.get("result") == "normal" and bool(cfg.get("enable_keyword", True))
                    and bool(cfg.get("variant_enabled", False)) and keywords):
                try: vhits = self.pipeline._variant_hits(combined_text, keywords, cfg) if self.pipeline else []
                except Exception: vhits = []
                if vhits:
                    variant_hit = True
                    methods = [str(h.get("method") or "") for h in vhits if h.get("method")]
                    result = {**result, "result": "violation", "source": "keyword_variant",
                              "matched": ["变体:" + m for m in methods],
                              "reason": "疑似变体命中（" + "、".join(methods) + "）",
                              "severity": "low", "category_public": "关键词变体疑似",
                              "category_label": "关键词变体疑似", "confidence": 0.6,
                              "severity_label": "轻微（疑似变体）"}
        # 视觉结果优先级（文本未判违规时采用视觉结果）
        src = str(result.get("source") or ""); matched = list(result.get("matched") or [])
        is_keyword = bool(matched) and src in {"keyword", "keyword_variant"}
        if vision_out and vision_out.get("result") == "violation" and result.get("result") != "violation":
            result = {"result": "violation", "source": "vision", "matched": [],
                      "reason": str(vision_out.get("reason") or ""), "cache_hit": False,
                      "confidence": float(vision_out.get("confidence") or 0),
                      "severity": str(vision_out.get("severity") or "medium"),
                      "category_code": str(vision_out.get("category") or ""),
                      "category_label": str(vision_out.get("category") or ""),
                      "category_public": str(vision_out.get("category") or ""),
                      "prompt_tokens": int(vision_out.get("prompt_tokens") or 0),
                      "completion_tokens": int(vision_out.get("completion_tokens") or 0),
                      "total_tokens": int(vision_out.get("total_tokens") or 0),
                      "cached_tokens": int(vision_out.get("cached_tokens") or 0),
                      "model": str(vision_out.get("model") or "")}
            src = "vision"; matched = []
        elif vision_out and vision_out.get("result") == "normal" and result.get("result") == "normal" and combined_text:
            result = {**result, "source": "vision", "reason": str(vision_out.get("reason") or result.get("reason") or ""),
                      "confidence": float(vision_out.get("confidence") or 0),
                      "severity": str(vision_out.get("severity") or ""),
                      "prompt_tokens": int(vision_out.get("prompt_tokens") or 0),
                      "completion_tokens": int(vision_out.get("completion_tokens") or 0),
                      "total_tokens": int(vision_out.get("total_tokens") or 0),
                      "cached_tokens": int(vision_out.get("cached_tokens") or 0),
                      "model": str(vision_out.get("model") or "")}
            src = "vision"
        variant_hit = bool(result.get("source") == "keyword_variant")
        model_hit = src == "model" and str(result.get("result") or "") == "violation"
        vision_hit = src == "vision" and str(result.get("result") or "") == "violation"
        model_enabled = bool(cfg.get("enable_model", False))
        if is_keyword and variant_hit: layer = "变体检测（关键词增强）"
        elif is_keyword: layer = "关键词 / 词库 / 正则"
        elif vision_hit: layer = "图片视觉审核"
        elif src == "vision" and str(result.get("result") or "") == "normal": layer = "图片视觉审核（未发现违规）"
        elif model_hit: layer = "模型语义审核"
        elif model_called and str(result.get("result") or "") == "normal": layer = "模型语义审核（未发现违规）"
        elif model_called and model_error: layer = "模型调用失败"
        elif not model_enabled and combined_text and result.get("result") == "normal": layer = "未命中（仅关键词层，模型未开启）"
        else: layer = "未命中"
        suggested = "不处理"; plan_info = {}
        if result.get("result") == "violation":
            try:
                plan = self._penalty_plan(group_id, "test_user", cfg, result, prior_override=prior_offenses)
                plan_info = {k: plan.get(k) for k in ("action", "minutes", "seconds", "severity_effective",
                                                       "severity_original", "prior_offenses", "escalation", "reason", "smart", "todo")}
                amap = {"notice": "仅警告提醒", "recall_warn": "撤回并警告", "mute": "禁言", "recall_mute": "撤回并禁言",
                        "recall": "仅撤回", "todo": "转人工复核", "none": "置信度不足，不处罚"}
                act = str(plan.get("action") or "notice")
                suggested = amap.get(act, act) + (f"（{plan.get('minutes')} 分钟）" if plan.get("minutes") else "")
            except Exception:
                suggested = "按群固定动作执行"
        visual = {
            "verdict": str(result.get("result") or ""), "source": src, "layer": layer,
            "keyword_enabled": bool(cfg.get("enable_keyword", True)), "model_enabled": model_enabled,
            "variant_enabled": bool(cfg.get("variant_enabled", False)),
            "keyword_hit": bool(is_keyword and not variant_hit), "variant_hit": bool(variant_hit),
            "model_hit": bool(model_hit), "vision_hit": bool(vision_hit),
            "model_called": model_called or vision_out is not None, "model_cache_hit": bool(result.get("model_cache_hit")),
            "model_error": model_error or vision_error, "model_used": str(result.get("model") or ""),
            "model_reason": str(result.get("reason") or ""), "matched": matched,
            "category_code": str(result.get("category_code") or ""), "category_label": str(result.get("category_label") or ""),
            "category_public": str(result.get("category_public") or ""), "severity": str(result.get("severity") or ""),
            "severity_label": str(result.get("severity_label") or ""), "confidence": float(result.get("confidence") or 0),
            "token_usage": {"prompt": int(result.get("prompt_tokens") or 0), "completion": int(result.get("completion_tokens") or 0),
                            "total": int(result.get("total_tokens") or 0), "cached": int(result.get("cached_tokens") or 0),
                            "cache_token_rate": round((int(result.get("cached_tokens") or 0) * 100.0 / max(1, int(result.get("prompt_tokens") or 0))), 1) if int(result.get("prompt_tokens") or 0) > 0 else 0},
            "latency_ms": int(result.get("latency_ms") or 0), "suggested_action": suggested, "plan": plan_info,
            "prior_offenses": prior_offenses,
            "smart_penalty": bool((self._settings() or {}).get("smart_penalty", False)),
            "transcript": voice_text, "file_text_preview": file_text[:500],
            "note": "综合测试：按本群当前开启的审核来源模拟（关键词/变体/模型/视觉/语音/文件）；只做判定与处罚方案模拟，不执行处罚、不写入判定记录。",
            "dimensions": [
                {"key": "keyword", "name": "关键词/词库/正则", "state": ("hit" if (is_keyword and not variant_hit) else ("miss" if bool(cfg.get("enable_keyword", True)) else "off")),
                 "detail": ("命中：" + "、".join(matched)) if (is_keyword and not variant_hit) else ("已启用，未命中" if bool(cfg.get("enable_keyword", True)) else "未启用")},
                {"key": "variant", "name": "变体检测", "state": ("hit" if variant_hit else ("miss" if bool(cfg.get("variant_enabled", False)) else "off")),
                 "detail": ("命中：" + "、".join(matched)) if variant_hit else ("已启用，未命中" if bool(cfg.get("variant_enabled", False)) else "未启用")},
                {"key": "model", "name": "模型语义", "state": ("hit" if model_hit else ("error" if model_error else ("on" if model_called else ("miss" if model_enabled else "off")))),
                 "detail": (str(result.get("model") or "模型") + (" 命中" if model_hit else " 未命中")) if model_called else ("模型调用失败" if model_error else ("模型已开启，关键词层已短路" if model_enabled else "未启用"))},
                {"key": "vision", "name": "图片视觉", "state": dims["vision"]["state"], "detail": dims["vision"]["detail"]},
                {"key": "file", "name": "文件文本", "state": dims["file"]["state"], "detail": dims["file"]["detail"]},
                {"key": "voice", "name": "语音转写", "state": dims["voice"]["state"], "detail": dims["voice"]["detail"]},
            ],
        }
        return json_response({"ok": True, "result": result, "visual": visual, "cache": self.moderation.cache.stats()})
    async def web_verdicts_get(self):
        """中文说明：QGM2-审核记录"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            group_id = str(_query_arg('group_id') or '')
            try:
                limit = int(_query_arg('limit') or 50)
            except Exception:
                limit = 50
            _rows = self.store.recent_verdicts(group_id, limit)
            from ...core.common import member_display_name
            for _r in _rows:
                _uid = str(_r.get('user_id') or '')
                _mem = None
                try: _mem = self.store.get_member(str(_r.get('group_id') or group_id), _uid)
                except Exception: _mem = None
                _r['member_name'] = str((_mem or {}).get('username') or (_mem or {}).get('group_nickname') or _r.get('target_name') or _uid or '-')
                if _r.get('reporter'):
                    _rp = None
                    try: _rp = self.store.get_member(str(_r.get('group_id') or group_id), str(_r.get('reporter')))
                    except Exception: _rp = None
                    _r['reporter_name'] = member_display_name(_rp, str(_r.get('reporter')))
            return json_response({'ok': True, 'verdicts': _rows})
    async def web_approval_requests(self):
        """中文说明：QGM2-入群申请"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            group_id = str(_query_arg('group_id') or '')
            force = str(_query_arg('force') or '') in {'true', '1', 'yes'}
            ck = ('join_requests', group_id)
            if not force:
                cached = self._approval_cache_get(ck)
                if cached is not None:
                    return json_response(cached)
            client = self._qq_client_for_group(group_id)
            if client is None:
                return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '无法获取该群对应的 QQ 官机凭据'}})
            else:
                try:
                    data = await client.get_join_requests(group_id, limit=50)
                    requests = list(data.get('requests') or data.get('list') or [])
                    # 同步本地 pending 申请：QQ 列表可能滞后或仅返回部分；未出现在 QQ 列表中的本地 pending 也合并展示，
                    # 保证总览「当前群待审批」与审批页「待处理」数量一致，approve/reject 时再用 join_request_id 校验。
                    try:
                        seen = {str(x.get('member_openid') or x.get('openid') or '') for x in requests if isinstance(x, dict)}
                        for q in self.store.list_join_requests(group_id, 'pending'):
                            uid = str(q.get('member_openid') or '')
                            if not uid or uid in seen: continue
                            raw = self.store.get_join_request_raw(group_id, uid) or {}
                            requests.append({
                                'member_openid': uid, 'username': q.get('username') or '', 'verify_info': q.get('verify_info') or '',
                                'risk_tips': q.get('risk_tips') or '', 'status': 'pending',
                                'join_request_id': str(raw.get('join_request_id') or raw.get('join_request_id_str') or ''),
                                'apply_at': raw.get('apply_at') or raw.get('created_at') or q.get('updated_at'),
                                'local_pending': True,
                            })
                            seen.add(uid)
                    except Exception:
                        pass
                    resp = {'ok': True, 'requests': requests, 'next_cursor': data.get('next_cursor') or ''}
                    self._approval_cache_set(ck, resp, ttl=5.0)
                    return json_response(resp)
                except QQAPIError as exc:
                    return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message, 'retryable': exc.retryable}})
    async def web_approval_action(self):
        """中文说明：QGM2-入群审批"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                group_id = str(payload.get('group_id') or '').strip()
                member_openid = str(payload.get('member_openid') or '').strip()
                action = str(payload.get('action') or '').strip().lower()
                if not group_id or not member_openid or action not in {'reject', 'approve'}:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '参数无效'}})
                else:
                    client = self._qq_client_for_group(group_id)
                    if client is None:
                        return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '无法获取该群对应的 QQ 官机凭据'}})
                    else:
                        try:
                            _jrid = await self._resolve_join_request_id(group_id, member_openid, client)
                            if not _jrid:
                                return json_response({"ok": False, "error": {"code": "MISSING_JOIN_REQUEST_ID", "message": "缺少 join_request_id，请让申请人重新提交申请"}}, status_code=400)
                            await client.approval_join_request(group_id, member_openid, approve=action == 'approve', reject_reason=str(payload.get('reason') or ''), join_request_id=_jrid)
                            self._approval_cache_clear()
                            self.store.audit('INFO', 'web/approval', f'{action} tail={member_openid[(-6):]}')
                            return json_response({'ok': True, 'action': action})
                        except QQAPIError as exc:
                            return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message, 'retryable': exc.retryable}})
    async def web_backup_create(self):
        """中文说明：QGM2-创建备份"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            try:
                info = backup_sqlite(self.store, Path(self.data_dir) / 'backups', kind='manual', reason='manual')
                self.store.audit('INFO', 'backup', f"created {info['name']}")
                return json_response({'ok': True, 'backup': info})
            except Exception as exc:
                self._log('ERROR', 'backup', f'create failed error={type(exc).__name__}: {str(exc)[:160]}', op='create', result='failed')
                return json_response({'ok': False, 'error': {'code': 'INTERNAL_ERROR', 'message': f'备份失败：{type(exc).__name__}'}})
    async def web_backup_list(self):
        """中文说明：QGM2-备份列表"""
        return json_response({'ok': True, 'backups': list_backups(Path(self.data_dir) / 'backups')})
    async def web_backup_export(self):
        """中文说明：QGM2-导出下载备份"""
        name = str(_query_arg('name') or '').strip()
        if not name:
            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '备份名必填'}})
        else:
            try:
                path = backup_file_path(Path(self.data_dir) / 'backups', name)
            except FileNotFoundError:
                return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '备份不存在'}})
            except ValueError as exc:
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:120]}})
            try:
                if self.store:
                    self.store.audit('INFO', 'backup', f'exported {name}')
                self._log('INFO', 'backup', f'exported name={name} size={path.stat().st_size}', op='export', result='ok')
            except Exception:
                pass
            return file_response(path, filename=name, content_type='application/octet-stream')
    async def web_backup_delete(self):
        """中文说明：QGM2-删除备份"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict) or payload.get('confirm') is not True:
                return json_response({'ok': False, 'error': {'code': 'CONFIRM_REQUIRED', 'message': '删除备份需要 confirm=true'}})
            else:
                name = str(payload.get('name') or '').strip()
                if not name:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '备份名必填'}})
                else:
                    try:
                        delete_backup(Path(self.data_dir) / 'backups', name)
                        self.store.audit('INFO', 'backup', f'deleted {name}')
                        self._log('INFO', 'backup', f'deleted name={name}', op='delete', result='ok')
                        return json_response({'ok': True, 'deleted': name})
                    except FileNotFoundError:
                        return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '备份不存在'}})
                    except ValueError as exc:
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:120]}})
    async def web_backup_import(self):
        """中文说明：QGM2-导入备份文件"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict) or payload.get('confirm') is not True:
                return json_response({'ok': False, 'error': {'code': 'CONFIRM_REQUIRED', 'message': '导入备份需要 confirm=true'}})
            else:
                filename = str(payload.get('filename') or '').strip()
                b64 = str(payload.get('data_base64') or payload.get('data') or '').strip()
                if not b64:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '备份文件内容为空'}})
                else:
                    if len(b64) > MAX_IMPORT_BYTES * 4 // 3 + 2048:
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '备份文件超过 32MB 限制'}})
                    else:
                        try:
                            raw = base64.b64decode(b64, validate=True)
                        except Exception:
                            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '文件内容不是有效的 Base64'}})
                        try:
                            info = import_backup(Path(self.data_dir) / 'backups', filename, raw, reason='import')
                            self.store.audit('INFO', 'backup', f"imported {info['name']} from={filename or '-'}")
                            self._log('INFO', 'backup', f"imported name={info['name']} size={info.get('size')}", op='import', result='ok')
                            return json_response({'ok': True, 'backup': info, 'message': '备份已导入列表，点「恢复」才会覆盖当前数据'})
                        except ValueError as exc:
                            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:160]}})
                        except Exception as exc:
                            self._log('ERROR', 'backup', f'import failed error={type(exc).__name__}: {str(exc)[:160]}', op='import', result='failed')
                            return json_response({'ok': False, 'error': {'code': 'INTERNAL_ERROR', 'message': f'导入失败：{type(exc).__name__}'}})
    async def web_auto_approval_list(self):
        # ***<module>.QQGroupManagerV2.web_auto_approval_list: Failure: Different control flow
        """中文说明：QGM2-自动审批策略"""
        platform_id = str(_query_arg('platform_id') or '')
        force = str(_query_arg('force') or '') in {'true', '1', 'yes'}
        ck = ('strategies', platform_id)
        if not force:
            cached = self._approval_cache_get(ck)
            if cached is not None:
                return json_response(cached)
        client = get_qq_client(self.context, platform_id) if platform_id else None
        if client is None:
            return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '需要 platform_id 且平台凭据可用'}})
        else:
            try:
                data = await client.list_join_approval_strategies()
                rows = []
                for s in (data or {}).get('strategies') or (data or {}).get('list') or []:
                    gids = [str(x) for x in s.get('group_ids') or []]
                    gopens = [str(x) for x in s.get('group_openids') or []]
                    expire_at = str(s.get('expire_at') or '')
                    left_days = None
                    if expire_at:
                        try:
                            dt = datetime.fromisoformat(expire_at.replace('Z', '+00:00'))
                            if dt.tzinfo is None:
                                dt = dt.replace(tzinfo=timezone.utc)
                            left_days = max(0, (dt - datetime.now(timezone.utc)).days)
                        except Exception:
                            left_days = None
                    en = str(s.get('is_enable') or '').strip().lower() in {'1', 'on', 'true', 'yes'}
                    rows.append({'strategy_id': str(s.get('strategy_id') or ''), 'remark': str(s.get('remark') or ''), 'is_enable': en, 'enabled': en, 'group_ids': gids, 'group_openids': gopens, 'group_count': len(gids) + len(gopens), 'group_mode': ('id' if (gids and not gopens) else ('openid' if (gopens and not gids) else ('mixed' if (gids and gopens) else 'openid'))), 'whitelist_user_count': int(s.get('whitelist_user_count') or 0), 'expire_in_days': left_days, 'created_at': str(s.get('created_at') or ''), 'updated_at': str(s.get('updated_at') or '')})
                resp = {'ok': True, 'strategies': rows, 'data': data}
                self._approval_cache_set(ck, resp, ttl=10.0)
                return json_response(resp)
            except QQAPIError as exc:
                return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message, 'retryable': exc.retryable}})
    async def web_members_get(self):
        """中文说明：QGM2-成员列表"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            group_id = str(_query_arg('group_id') or '').strip()
            if not group_id:
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
            else:
                q = str(_query_arg('q') or '')
                status = str(_query_arg('status') or '')
                try:
                    limit = int(_query_arg('limit') or 50)
                    offset = int(_query_arg('offset') or 0)
                except Exception:
                    limit, offset = (50, 0)
                rows = self.store.list_members(group_id, q, status, limit, offset)
                # 身份标记：QQ 群主/群管理员来自群消息 member_role；AstrBot 管理员来自宿主 admins_id；本群管理员来自插件提醒名单
                astrbot_admins = set()
                try:
                    cfgs = []
                    if getattr(self, 'context', None) is not None:
                        try: cfgs.append(self.context.get_config() or {})
                        except Exception: pass
                        try:
                            pid = str(group_id).split('::', 1)[0]
                            cfgs.append(self.context.get_config(umo=f"{pid}:GroupMessage:0") or {})
                        except Exception: pass
                    for cfg in cfgs:
                        raw_admins = (cfg or {}).get('admins_id') or []
                        if isinstance(raw_admins, str): raw_admins = [x.strip() for x in raw_admins.replace('\n', ',').split(',') if x.strip()]
                        for x in raw_admins: astrbot_admins.add(str(x))
                except Exception:
                    astrbot_admins = set()
                plugin_admins = {}
                try:
                    for a in (self.store.list_reminder_admins(group_id) or []):
                        if isinstance(a, dict) and a.get('user_id'):
                            plugin_admins[str(a['user_id'])] = str(a.get('role') or 'admin')
                except Exception:
                    plugin_admins = {}
                role_cn = {'owner': '群主', 'admin': '群管理员', 'member': '普通成员', 'administrator': '群管理员'}
                for row in rows:
                    raw_role = str(row.get('role') or 'member').strip().lower()
                    row['role'] = raw_role
                    row['role_label'] = role_cn.get(raw_role, raw_role or '普通成员')
                    oid = str(row.get('openid') or '')
                    row['is_astrbot_admin'] = oid in astrbot_admins
                    row['is_plugin_admin'] = oid in plugin_admins
                    row['plugin_admin_role'] = plugin_admins.get(oid, '')
                return json_response({'ok': True, 'members': rows, 'stats': self.store.member_stats(group_id)})
    async def web_members_update(self):
        """中文说明：QGM2-成员更新"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                group_id = str(payload.get('group_id') or '').strip()
                openid = str(payload.get('openid') or '').strip()
                if not group_id or not openid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/openid 必填'}})
                else:
                    fields = {k: payload[k] for k in ['username', 'group_nickname', 'note', 'status'] if k in payload}
                    if not self.store.update_member_fields(group_id, openid, **fields):
                        return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '成员不存在'}})
                    else:
                        self.store.audit('INFO', 'web/members', f"update tail={openid[(-6):]} fields={','.join(sorted(fields))}")
                        return json_response({'ok': True, 'member': self.store.get_member(group_id, openid)})
    async def web_lexicons_get(self):
        """中文说明：QGM2-词库列表"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            group_id = str(_query_arg('group_id') or '')
            return json_response({'ok': True, 'lexicons': self.store.list_lexicons(), 'group_keywords': self.lexicons.keywords_for_group(group_id) if group_id and self.lexicons else []})
    async def web_lexicons_set(self):
        """中文说明：QGM2-保存词库"""
        if self.store is None or self.lexicons is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                name = str(payload.get('name') or '')
                words = payload.get('words')
                if not name or not isinstance(words, list):
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'name/words 必填'}})
                else:
                    try:
                        row = self.lexicons.upsert_keywords(name, words, enabled=bool(payload.get('enabled', True)))
                        self.store.audit('INFO', 'web/lexicons', f'upsert {name} count={len(words)}')
                        return json_response({'ok': True, 'lexicon': row})
                    except Exception as exc:
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:120]}})
    async def web_rules_get(self):
        """中文说明：QGM2-群规列表"""
        if self.store is None or self.rules is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            gid = str(_query_arg('group_id') or '').strip()
            if not gid:
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
            else:
                return json_response({'ok': True, 'rules': self.rules.list(gid, enabled_only=False)})
    async def web_rules_templates(self):
        """中文说明：QGM2-群规模板列表"""
        return json_response({'ok': True, 'templates': rule_templates.list_templates()})
    async def web_rules_apply_template(self):
        """中文说明：QGM2-套用群规模板"""
        if self.store is None or self.rules is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                name = str(payload.get('name') or '').strip()
                if not gid or not name:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/name 必填'}})
                else:
                    tpl = rule_templates.TEMPLATES.get(name)
                    if not tpl:
                        return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': f'没有模板「{name}」'}})
                    else:
                        existing = {str(r.get('content') or '') for r in self.rules.list(gid, enabled_only=False)}
                        added = 0
                        for r in rule_templates.rules_for(name):
                            if r['content'] in existing:
                                continue
                            else:
                                self.rules.add(gid, r['content'], r.get('severity') or 'normal', int(r.get('mute_minutes') or 0))
                                existing.add(r['content'])
                                added += 1
                        total = len(self.rules.list(gid, enabled_only=False))
                        self.store.audit('INFO', 'rules', f'apply_template name={name} group={gid[:8]} added={added}')
                        return json_response({'ok': True, 'name': name, 'added': added, 'total': total, 'rules': self.rules.list(gid, enabled_only=False)})
    async def web_lexicons_import(self):
        """中文说明：QGM2-导入1.20词库JSON"""
        if self.store is None or self.lexicons is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                filename = str(payload.get('filename') or '').strip()
                raw_b64 = str(payload.get('data_base64') or '').strip()
                text_data = payload.get('text')
                if raw_b64:
                    if len(raw_b64) > 4194304:
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '词库文件超过 3MB 限制'}})
                    else:
                        try:
                            raw = base64.b64decode(raw_b64, validate=True)
                        except Exception:
                            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '文件内容不是有效的 Base64'}})
                        try:
                            doc = json.loads(raw.decode('utf-8', 'ignore'))
                        except Exception:
                            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '词库文件不是有效的 JSON'}})
                else:
                    if isinstance(text_data, (dict, list)):
                        doc = text_data
                    else:
                        if isinstance(text_data, str) and text_data.strip():
                            try:
                                doc = json.loads(text_data)
                            except Exception:
                                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '词库 JSON 格式无效'}})
                        else:
                            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请提供词库文件或 JSON 内容'}})
                try:
                    is_bulk = isinstance(doc, list) and bool(doc) and all((isinstance(x, dict) for x in doc))
                    docs = doc if is_bulk else [doc]
                    imported = []
                    for item in docs[:200]:
                        stem = Path(filename).stem if filename else '导入词库'
                        row = parse_lexicon_document(item, stem, default_enabled=True, source='import')
                        existed = self.store.get_lexicon(row['name']) is not None
                        self.store.upsert_lexicon(row['name'], row['data'], row['kind'], bool(payload.get('enabled', row['enabled'])))
                        self.lexicons.invalidate()
                        count = lexicon_item_count({'data': row['data']})
                        imported.append({'name': row['name'], 'kind': row['kind'], 'count': count, 'enabled': bool(payload.get('enabled', row['enabled'])), 'overwritten': existed})
                    self.store.audit('INFO', 'lexicons', f"import files count={len(imported)} names={','.join((x['name'] for x in imported))[:120]}")
                    if not is_bulk and len(imported) == 1:
                        it = imported[0]
                        return json_response({'ok': True, 'name': it['name'], 'kind': it['kind'], 'count': it['count'], 'enabled': it['enabled'], 'overwritten': it['overwritten'], 'imported': imported, 'message': ('已更新同名词库' if it['overwritten'] else '已导入词库') + f"：{it['name']}（{it['count']} 条）"})
                    else:
                        return json_response({'ok': True, 'imported': imported, 'count': len(imported), 'message': f'已导入/更新 {len(imported)} 个词库'})
                except ValueError as exc:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:160]}})
                except Exception as exc:
                    return json_response({'ok': False, 'error': {'code': 'INTERNAL_ERROR', 'message': f'导入失败：{type(exc).__name__}'}})
    async def web_rules_add(self):
        """中文说明：QGM2-添加群规"""
        if self.store is None or self.rules is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                content = str(payload.get('content') or '').strip()
                if not gid or not content:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/content 必填'}})
                else:
                    try:
                        rid = self.rules.add(gid, content, str(payload.get('severity') or 'normal'), int(payload.get('mute_minutes') or 0))
                        self.store.audit('INFO', 'web/rules', f'add rule group={gid[:8]} id={rid}')
                        return json_response({'ok': True, 'id': rid, 'rules': self.rules.list(gid, enabled_only=False)})
                    except Exception as exc:
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:120]}})
    async def web_logs_files(self):
        """中文说明：QGM2-每日日志文件"""
        if getattr(self, 'day_log', None) is None:
            return json_response({'ok': True, 'files': [], 'dir': ''})
        else:
            return json_response({'ok': True, 'files': self.day_log.list_files(30), 'dir': str(self.day_log.root)})
    async def web_logs_file_read(self):
        """中文说明：QGM2-读取每日日志"""
        if getattr(self, 'day_log', None) is None:
            return json_response({'ok': False, 'error': {'code': 'LOG_UNAVAILABLE', 'message': '日志文件不可用'}})
        else:
            name = str(_query_arg('name') or '')
            text = self.day_log.read(name)
            if text is None:
                return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '日志文件不存在或名称非法'}})
            else:
                return json_response({'ok': True, 'name': name, 'content': text})
    async def web_logs_stream(self):
        """SSE realtime stream backed by the in-memory LogBuffer.

        Polls the buffer with a short async sleep instead of blocking worker
        threads/queues, so stale or leaked event streams can never exhaust
        AstrBot's thread pool. Each stream also self-closes after 10 minutes;
        the frontend reconnects automatically.
        """
        async def gen():
            if int(getattr(self, "_log_stream_count", 0) or 0) >= 4:
                yield ": busy\n\n"
                return
            self._log_stream_count = int(getattr(self, "_log_stream_count", 0) or 0) + 1
            last = self.log_buffer.last_index
            started = time.time()
            try:
                yield ": connected\n\n"
                hist = str(_query_arg("history") or "0") != "0"
                if hist:
                    for e in self.log_buffer.query(limit=100):
                        yield "data: " + json.dumps(e, ensure_ascii=False) + "\n\n"
                idle = 0
                while not getattr(self, "_unloaded", False):
                    await asyncio.sleep(0.5)
                    if time.time() - started > 600:
                        yield ": bye\n\n"
                        break
                    items = self.log_buffer.get_since(last, 200)
                    if items:
                        for e in items:
                            try:
                                last = max(last, int(e.get("index") or 0))
                            except Exception:
                                pass
                            yield "data: " + json.dumps(e, ensure_ascii=False) + "\n\n"
                        idle = 0
                    else:
                        idle += 1
                        if idle >= 30:
                            idle = 0
                            yield ": keepalive\n\n"
            except asyncio.CancelledError:
                pass
            finally:
                self._log_stream_count = max(0, int(getattr(self, "_log_stream_count", 0) or 0) - 1)
        return stream_response(gen(), headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    async def web_audit_log_stream(self):
        """审计日志 SSE：只推送 module 以 audit/ 开头的审计事件（不暴露运行日志）。

        复用内存 LogBuffer，避免新增线程/队列；每 0.5 秒增量轮询，连接持续保持，
        不按时间自动断开（仅由前端关闭/离页或客户端断开触发 CancelledError 清理），
        与 /logs/stream 一样限制并发连接数。
        """
        async def gen():
            if int(getattr(self, "_log_stream_count", 0) or 0) >= 4:
                yield ": busy\n\n"
                return
            self._log_stream_count = int(getattr(self, "_log_stream_count", 0) or 0) + 1
            last = self.log_buffer.last_index
            try:
                yield ": connected\n\n"
                hist = str(_query_arg("history") or "0") != "0"
                if hist:
                    for e in self.log_buffer.query(limit=100):
                        if str(e.get("module") or "").startswith("audit/"):
                            yield "data: " + json.dumps(e, ensure_ascii=False) + "\n\n"
                idle = 0
                while not getattr(self, "_unloaded", False):
                    await asyncio.sleep(0.5)
                    items = self.log_buffer.get_since(last, 200)
                    if items:
                        for e in items:
                            try:
                                last = max(last, int(e.get("index") or 0))
                            except Exception:
                                pass
                            if str(e.get("module") or "").startswith("audit/"):
                                yield "data: " + json.dumps(e, ensure_ascii=False) + "\n\n"
                        idle = 0
                    else:
                        idle += 1
                        if idle >= 30:
                            idle = 0
                            yield ": keepalive\n\n"
                yield ": bye\n\n"
            except asyncio.CancelledError:
                pass
            finally:
                self._log_stream_count = max(0, int(getattr(self, "_log_stream_count", 0) or 0) - 1)
        return stream_response(gen(), headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    async def web_migration_v1_status(self):
        """1.x 旧数据自动迁移状态：是否检测到旧目录、是否已迁移、上次结果。"""
        try:
            from ...core.migration_v1 import find_v1_data_dir
            raw = self.store.get_setting("migration_v1_done", None) if self.store else None
            summary = None
            if raw:
                try: summary = json.loads(raw) if isinstance(raw, str) else raw
                except Exception: summary = None
            old = find_v1_data_dir(self.data_dir)
            return json_response({"ok": True, "done": raw is not None, "summary": summary,
                                  "old_dir_detected": old is not None, "old_dir": (old.name if old else "")})
        except Exception as exc:
            return json_response({"ok": False, "error": {"code": "STATUS_FAILED", "message": f"读取迁移状态失败：{type(exc).__name__}"}}, status_code=500)

    async def web_migration_v1_upload(self):
        """上传旧版 1.x 备份 zip 或数据文件（JSON/JSONL），自动识别并映射导入 2.0。"""
        try:
            payload = await request.json() or {}
            files = payload.get("files")
            if not isinstance(files, list) or not files:
                return json_response({"ok": False, "error": {"code": "NO_FILES", "message": "请选择要上传的旧版备份或数据文件"}}, status_code=400)
            from ...core.migration_v1 import import_v1_upload
            summary = import_v1_upload(self.store, self.data_dir, files)
            summary["imported_at"] = int(time.time())
            self.store.set_setting("migration_v1_done", json.dumps(summary, ensure_ascii=False))
            self.store.audit("INFO", "migration", "upload v1 data files", actor="网页管理员", action="上传并迁移 1.x 数据",
                             content=f"上传 {summary.get('uploaded_files', 0)} 个文件，迁移群 {summary.get('groups', 0)} / 成员 {summary.get('members', 0)} / 设置 {summary.get('settings', 0)} / 群规 {summary.get('rules', 0)} / 模板 {summary.get('templates', 0)} / 判定 {summary.get('verdicts', 0)} / 申诉 {summary.get('appeals', 0)} / 词库 {summary.get('lexicons', 0)}",
                             result="成功")
            self._log("INFO", "migration", "v1_upload_migrated", op="migrate", result="ok", content=f"上传并迁移 1.x 数据完成：{json.dumps(summary, ensure_ascii=False)[:300]}")
            return json_response({"ok": True, "summary": summary})
        except ValueError as exc:
            return json_response({"ok": False, "error": {"code": "INVALID_UPLOAD", "message": str(exc)}}, status_code=400)
        except Exception as exc:
            return json_response({"ok": False, "error": {"code": "MIGRATE_FAILED", "message": f"迁移处理失败：{type(exc).__name__}: {str(exc)[:120]}"}}, status_code=500)

    async def web_data_files_get(self):
        """列出插件数据目录内全部文件（数据库/日志/备份/证据/模板/其他）。"""
        try:
            from ...core.datafiles import list_data_files
            data = list_data_files(self.data_dir)
            _lim_mb = int((self._settings() or {}).get("storage_max_mb") or 0) if hasattr(self, "_settings") else 0
            _lim = _lim_mb * 1024 * 1024 if _lim_mb > 0 else 0
            data.update({"storage_limit_mb": _lim_mb, "storage_limit_bytes": _lim,
                         "over_limit": bool(_lim and int(data.get("total_size") or 0) > _lim)})
            return json_response({"ok": True, **data})
        except Exception as exc:
            return json_response({"ok": False, "error": {"code": "LIST_FAILED", "message": f"读取数据文件失败：{type(exc).__name__}"}}, status_code=500)

    def _rebuild_store_after_db_wipe(self):
        """删除活动数据库文件后重新建空库并初始化词库，避免插件继续时报缺表。"""
        try:
            if self.store is not None:
                self.store.init()
                try:
                    wp = PLUGIN_ROOT / "lexicons"
                    if wp.is_dir():
                        seed_builtin_lexicons(self.store, wp)
                except Exception:
                    pass
        except Exception:
            pass

    async def web_data_file_delete(self):
        """删除单个数据文件；若删除 qgm2.sqlite3（或 -wal/-shm）则清空重建数据库。"""
        try:
            payload = await request.json() or {}
            rel = str(payload.get("path") or "")
            if payload.get("confirm") is not True:
                return json_response({"ok": False, "error": {"code": "CONFIRM_REQUIRED", "message": "需要 confirm=true 确认删除"}}, status_code=400)
            from ...core.datafiles import delete_one, db_role_of, clear_all
            role = db_role_of(rel)
            if role and role["role"] == "main":
                n, size = clear_all(self.data_dir)
                self._rebuild_store_after_db_wipe()
                self.store.audit("WARN", "system", f"wipe database files={n}", actor="网页管理员", action="删除主数据库并重建",
                                 content=f"删除主数据库（连同全部数据文件）{n} 个，共 {size} 字节；已重建空数据库", result="成功")
                return json_response({"ok": True, "database_reset": True, "deleted": n, "freed": size, "message": "主数据库已重建为空库"})
            if role and role["role"] == "wal":
                # WAL 包含尚未合并的事务：先 checkpoint 写回主库，再只删除 WAL 文件
                try:
                    conn = self.store._connect()
                    try:
                        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                        conn.commit()
                    finally:
                        conn.close()
                except Exception as exc:
                    return json_response({"ok": False, "error": {"code": "WAL_CHECKPOINT_FAILED", "message": f"WAL 合并主库失败：{type(exc).__name__}"}}, status_code=500)
                path, size = delete_one(self.data_dir, rel)
                self.store.audit("INFO", "system", f"delete wal file={path}", actor="网页管理员", action="合并并删除 WAL",
                                 content=f"WAL 已 checkpoint 合并到主库并删除：{path}（{size} 字节）", result="成功")
                return json_response({"ok": True, "deleted": 1, "freed": size, "path": path, "message": "WAL 已合并到主库并移除，业务数据未清空"})
            if role and role["role"] == "shm":
                path, size = delete_one(self.data_dir, rel)
                try:
                    self._rebuild_store_after_db_wipe()  # 仅确保目录/DB 可用；不会清空主库
                except Exception:
                    pass
                self.store.audit("INFO", "system", f"delete shm file={path}", actor="网页管理员", action="删除共享内存索引",
                                 content=f"删除 SQLite 共享内存索引：{path}（{size} 字节），不影响业务数据", result="成功")
                return json_response({"ok": True, "deleted": 1, "freed": size, "path": path, "message": "共享内存索引已删除，SQLite 将自动重建"})
            path, size = delete_one(self.data_dir, rel)
            self.store.audit("INFO", "system", f"delete data file={path}", actor="网页管理员", action="删除数据文件",
                             content=f"删除数据文件：{path}（{size} 字节）", result="成功")
            return json_response({"ok": True, "deleted": 1, "freed": size, "path": path})
        except FileNotFoundError:
            return json_response({"ok": False, "error": {"code": "NOT_FOUND", "message": "文件不存在"}}, status_code=404)
        except ValueError as exc:
            return json_response({"ok": False, "error": {"code": "INVALID_PATH", "message": str(exc)}}, status_code=400)
        except Exception as exc:
            return json_response({"ok": False, "error": {"code": "DELETE_FAILED", "message": f"删除失败：{type(exc).__name__}"}}, status_code=500)

    async def web_data_files_clear(self):
        """一键删除全部数据文件；自动重建空数据库与目录，保证插件仍可工作。"""
        try:
            payload = await request.json() or {}
            if payload.get("confirm") is not True:
                return json_response({"ok": False, "error": {"code": "CONFIRM_REQUIRED", "message": "需要 confirm=true 确认清空"}}, status_code=400)
            from ...core.datafiles import clear_all
            n, size = clear_all(self.data_dir)
            self._rebuild_store_after_db_wipe()
            self.store.audit("WARN", "system", f"clear all data files={n}", actor="网页管理员", action="清空全部数据文件",
                             content=f"一次性清空全部数据文件 {n} 个，共 {size} 字节；数据库已重建", result="成功")
            return json_response({"ok": True, "database_reset": True, "deleted": n, "freed": size})
        except Exception as exc:
            return json_response({"ok": False, "error": {"code": "CLEAR_FAILED", "message": f"清空失败：{type(exc).__name__}"}}, status_code=500)

    def _list_project_docs(self):
        """扫描文档中心收录的全部 Markdown（除 README.md / CHANGELOG.md）：docs/、根目录协作文档、lexicons/。"""
        out = []
        files = []
        seen_hashes = set(); seen_ids = set()
        docs_dir = PLUGIN_ROOT / "docs"
        if docs_dir.is_dir(): files.extend(sorted(docs_dir.glob("*.md")))
        for name in ("CONTRIBUTING.md", "SECURITY.md", "SUPPORT.md", "CODE_OF_CONDUCT.md"):
            fp = PLUGIN_ROOT / name
            if fp.is_file(): files.append(fp)
        lex_dir = PLUGIN_ROOT / "lexicons"
        if lex_dir.is_dir(): files.extend(sorted(lex_dir.glob("*.md")))
        for fp in files:
            if fp.name in ("README.md", "CHANGELOG.md"): continue
            try:
                rel = fp.relative_to(PLUGIN_ROOT).as_posix()
                text = fp.read_text(encoding="utf-8", errors="replace")
                _h = hashlib.sha256(re.sub(r"\s+", " ", text).strip().encode("utf-8")).hexdigest()
                if _h in seen_hashes:
                    continue
                seen_hashes.add(_h)
                title = fp.stem
                for line in text.splitlines()[:8]:
                    if line.startswith("# "): title = line[2:].strip(); break
                if rel == "docs/GUIDE.md": doc_id = "guide"
                elif rel == "docs/ISSUE-4-2.0-FIX.md": doc_id = "issue4"
                else: doc_id = rel[:-3].lower().replace("/", "-").replace("_", "-").replace(".", "-")
                if doc_id in seen_ids:
                    continue
                seen_ids.add(doc_id)
                try: updated = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(fp.stat().st_mtime))
                except Exception: updated = ""
                out.append({"id": doc_id, "file": rel, "title": title, "updated_at": updated})
            except Exception:
                continue
        out.sort(key=lambda x: (0 if x["id"] == "guide" else (1 if x["id"] == "issue4" else 2), x["file"]))
        return out

    async def web_docs_list_get(self):
        """文档中心：全部文档列表（不含 README/CHANGELOG）。"""
        try:
            return json_response({"ok": True, "docs": self._list_project_docs()})
        except Exception as exc:
            return json_response({"ok": False, "error": {"code": "LIST_FAILED", "message": f"读取文档列表失败：{type(exc).__name__}"}}, status_code=500)

    async def web_guide_get(self):
        """文档中心接口：按文档 id 读取白名单文档（只读、限大小，避免路径泄漏）。"""
        try:
            docs = self._list_project_docs()
            want = str(_query_arg('doc') or 'guide').strip().lower()
            if want == "issue-4-2-0-fix": want = "issue4"
            item = next((d for d in docs if d["id"] == want), None) or next((d for d in docs if d["id"] == "guide"), None)
            if not item:
                return json_response({"ok": False, "error": {"code": "NOT_FOUND", "message": "文档不存在"}}, status_code=404)
            path = (PLUGIN_ROOT / item["file"]).resolve()
            try: path.relative_to(PLUGIN_ROOT.resolve())
            except Exception:
                return json_response({"ok": False, "error": {"code": "INVALID_PATH", "message": "非法文档路径"}}, status_code=400)
            data = path.read_bytes()
            if len(data) > 4 * 1024 * 1024:
                return json_response({"ok": False, "error": {"code": "TOO_LARGE", "message": "文档过大"}}, status_code=400)
            return json_response({"ok": True, "doc": item["id"], "title": item["title"],
                                  "markdown": data.decode("utf-8", errors="replace"),
                                  "updated_at": item.get("updated_at") or ""})
        except Exception as exc:
            return json_response({"ok": False, "error": {"code": "READ_FAILED", "message": f"读取文档失败：{type(exc).__name__}"}}, status_code=500)

    async def web_logs_get(self):
        """中文说明：QGM2-插件日志"""
        level = str(_query_arg('level') or 'ALL').upper()
        q = str(_query_arg('q') or '')
        feature = str(_query_arg('feature') or '')
        bot = str(_query_arg('bot') or '')
        group = str(_query_arg('group') or '')
        date_str = str(_query_arg('date') or '').strip()
        buffer_only = str(_query_arg('buffer_only') or '') == '1'
        try:
            limit = int(_query_arg('limit') or 100)
        except Exception:
            limit = 100
        if date_str and getattr(self, 'day_log', None) is not None:
            rows = self.day_log.search_entries(level='' if level == 'ALL' else level, q=q, feature=feature, bot=bot, group=group, day=date_str, limit=limit)
            return json_response({'ok': True, 'logs': rows, 'stats': self.log_buffer.stats(), 'file_count': len(rows), 'date': date_str})
        else:
            buf = self.log_buffer.query(level, q, limit, feature=feature, bot=bot, group=group)
            if buffer_only:
                return json_response({'ok': True, 'logs': buf, 'stats': self.log_buffer.stats(), 'file_count': 0})
            else:
                file_entries = []
                if getattr(self, 'day_log', None) is not None:
                    try:
                        file_entries = self.day_log.read_entries(limit)
                        if level != 'ALL':
                            file_entries = [x for x in file_entries if str(x.get('level', '')).upper() == level]
                        if q:
                            ql = q.lower()
                            file_entries = [x for x in file_entries if ql in str(x.get('text', '')).lower()]
                        if feature:
                            file_entries = [x for x in file_entries if feature.lower() in str(x.get('module', '')).lower()]
                        if bot:
                            file_entries = [x for x in file_entries if bot.lower() in str(x.get('bot', '')).lower()]
                        if group:
                            file_entries = [x for x in file_entries if group.lower() in str(x.get('group', '')).lower()]
                    except Exception:
                        file_entries = []
                seen = set()
                merged = []
                for x in buf + file_entries:
                    key = (str(x.get('ts', '')), str(x.get('level', '')), str(x.get('module', '')), str(x.get('message', '')))
                    if key in seen:
                        continue
                    else:
                        seen.add(key)
                        merged.append(x)
                merged.sort(key=lambda x: str(x.get('ts', '')))
                merged = merged[-max(1, min(int(limit), 500)):]
                return json_response({'ok': True, 'logs': merged, 'stats': self.log_buffer.stats(), 'file_count': len(file_entries)})
    async def web_logs_file_delete(self):
        """中文说明：QGM2-删除日志文件"""
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
        else:
            if payload.get('confirm') is not True:
                return json_response({'ok': False, 'error': {'code': 'CONFIRM_REQUIRED', 'message': '删除日志文件需要 confirm=true'}})
            else:
                if getattr(self, 'day_log', None) is None:
                    return json_response({'ok': False, 'error': {'code': 'LOG_UNAVAILABLE', 'message': '日志文件不可用'}})
                else:
                    if payload.get('all') is True:
                        n = self.day_log.clear_all()
                        if self.store:
                            self.store.audit('INFO', 'logs', f'delete all files count={n}')
                        return json_response({'ok': True, 'deleted': n})
                    else:
                        name = str(payload.get('name') or _query_arg('name') or '').strip()
                        if not self.day_log.delete(name):
                            return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '日志文件不存在或名称非法'}})
                        else:
                            if self.store:
                                self.store.audit('INFO', 'logs', f'delete file={name}')
                            return json_response({'ok': True, 'deleted': name})
    async def web_logs_clear(self):
        """中文说明：QGM2-清理日志"""
        payload = await request.json(default={})
        if not isinstance(payload, dict) or payload.get('confirm') is not True:
            return json_response({'ok': False, 'error': {'code': 'CONFIRM_REQUIRED', 'message': '清理日志需要 confirm=true'}})
        else:
            n = self.log_buffer.clear()
            if self.store:
                self.store.audit('INFO', 'logs', f'clear count={n}')
            return json_response({'ok': True, 'cleared': n})
    async def web_diagnostics(self):
        """中文说明：QGM2-运行诊断"""
        checks = run_selfcheck(self.store, self.data_dir)
        blocking = [c for c in checks if c.get('status') == 'blocking']
        ok_checks = [c for c in checks if c.get('status') == 'ok']
        warnings = [{'code': str(c.get('code') or ''), 'title': str(c.get('title') or ''), 'detail': str(c.get('detail') or ''), 'action': str(c.get('action') or '')} for c in checks if c.get('status') != 'ok']
        if self.store:
            if self.store.get_meta('legacy_imported', '') != '1':
                warnings.append({'code': 'MIGRATION_NOT_RUN', 'title': '尚未导入 1.x 数据', 'action': '如需要请在迁移页预览后导入'})
            if not str(self._settings().get('default_model') or '').strip():
                warnings.append({'code': 'MODEL_NOT_CONFIGURED', 'title': '默认审核模型未配置', 'action': '只跑关键词，可在全局设置配置模型'})
            if not self.store.list_groups():
                warnings.append({'code': 'NO_GROUPS', 'title': '还没有群记录', 'action': '机器人收到群消息后会自动记录群'})
            if not bool(self._settings().get('auto_backup', True)):
                warnings.append({'code': 'AUTO_BACKUP_OFF', 'title': '自动备份已关闭', 'action': '建议开启自动备份'})
        else:
            warnings.append({'code': 'MAINTENANCE', 'title': '维护模式', 'action': '检查 Python sqlite3'})
        return json_response({'ok': True, 'checks': checks, 'blocking': blocking, 'passed': len(ok_checks), 'warnings': warnings})
    async def web_evidence_stats(self):
        """中文说明：QGM2-图片证据统计"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            return json_response({'ok': True, 'stats': self.store.evidence_stats()})
    async def web_evidence_cleanup(self):
        """中文说明：QGM2-图片证据清理"""
        if self.store is None or self.evidence is None:
            return json_response({"ok": False, "error": {"code": "SQLITE_UNAVAILABLE", "message": "当前为维护模式"}})
        payload = await request.json(default={})
        if not isinstance(payload, dict) or payload.get("confirm") is not True:
            return json_response({"ok": False, "error": {"code": "CONFIRM_REQUIRED", "message": "清理证据需要 confirm=true"}})
        res = self.evidence.cleanup(); self.store.audit("INFO", "evidence", f"cleanup removed={res['removed']}")
        return json_response({"ok": True, **res})
    async def web_appeals_get(self):
        """中文说明：QGM2-申诉列表"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            group_id = str(_query_arg('group_id') or '')
            status = str(_query_arg('status') or '')
            _rows = self.store.list_appeals(group_id, status)
            from ...core.common import member_display_name
            for _r in _rows:
                _uid = str(_r.get('user_id') or '')
                _mem = None
                try: _mem = self.store.get_member(str(_r.get('group_id') or group_id), _uid)
                except Exception: _mem = None
                _r['member_name'] = member_display_name(_mem, _uid)
            return json_response({'ok': True, 'appeals': _rows})
    async def web_appeals_create(self):
        """中文说明：QGM2-创建申诉"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '')
                uid = str(payload.get('user_id') or '')
                reason = str(payload.get('reason') or '')
                if not gid or not uid or (not reason):
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/user_id/reason 必填'}})
                else:
                    cfg = self.store.all_group_settings(gid)
                    if not bool(cfg.get('appeal_enabled', True)):
                        return json_response({'ok': False, 'error': {'code': 'APPEAL_DISABLED', 'message': '本群未开启申诉'}})
                    else:
                        vid = int(payload.get('verdict_id') or 0)
                        if vid:
                            pen = self.store.get_penalty_by_verdict(gid, vid)
                            if pen:
                                at = str(pen.get('action_type') or '')
                                if at == 'mute' and (not bool(cfg.get('appeal_allow_mute', True))):
                                    return json_response({'ok': False, 'error': {'code': 'APPEAL_TYPE_DISABLED', 'message': '本群不允许申诉禁言处罚'}})
                                else:
                                    if at == 'recall' and (not bool(cfg.get('appeal_allow_recall', True))):
                                        return json_response({'ok': False, 'error': {'code': 'APPEAL_TYPE_DISABLED', 'message': '本群不允许申诉撤回处罚'}})
                        max_day = int(cfg.get('appeal_max_per_day') or 5)
                        if self.store.count_user_appeals_today(gid, uid) >= max_day:
                            return json_response({'ok': False, 'error': {'code': 'APPEAL_LIMIT', 'message': f'今日申诉次数已达上限（{max_day}）'}})
                        else:
                            aid = self.store.create_appeal(gid, uid, reason, vid)
                            self.store.audit('INFO', 'appeals', f'create id={aid} group={gid[:8]}')
                            return json_response({'ok': True, 'id': aid})
    async def web_appeals_resolve(self):
        """中文说明：QGM2-处理申诉"""
        if self.store is None or self.appeals is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                try:
                    aid = int(payload.get('id') or 0)
                    result = str(payload.get('result') or '')
                    resolved_by = str(payload.get('resolved_by') or '')
                    if result not in {'accepted', 'rejected'} or aid <= 0:
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'id/result 无效'}})
                    else:
                        appeal = self.store.get_appeal(aid)
                        if not appeal or appeal.get('status') != 'pending':
                            return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '申诉不存在或已处理'}})
                        else:
                            _gid = str(appeal.get('group_id') or '')
                            client = self._qq_client_for_group(_gid) if result == 'accepted' else None
                            res = await self.appeals.resolve_and_revoke(aid, result, resolved_by, client)
                except Exception as exc:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:120]}})
                if not res:
                    return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '申诉不存在或已处理'}})
                else:
                    self.store.audit('INFO', 'appeals', f"resolve id={aid} result={result} revoke={res.get('revocation', {}).get('ok')}")
                    # 网页处理申诉后同步发送群内结果通知（与命令端一致）
                    notified = False
                    try:
                        _gid = str(appeal.get('group_id') or '')
                        _pid, _ = self._scope_parts(_gid)
                        _key = 'msg_appeal_accepted' if result == 'accepted' else 'msg_appeal_rejected'
                        _uid = str(appeal.get('user_id') or '')
                        _tname = ''
                        try:
                            _v = self.store.get_verdict(int(appeal.get('verdict_id') or 0)) or {}
                            _tname = str(_v.get('target_name') or '')
                        except Exception:
                            _tname = ''
                        _vars = {'编号': aid, '记录编号': appeal.get('verdict_id') or aid,
                                 '成员昵称': _tname or _uid, '成员': _tname or _uid,
                                 '判定依据': f"申诉 #{aid} 复核驳回" if result != 'accepted' else f"申诉 #{aid} 复核通过",
                                 '原因': '维持原处罚' if result != 'accepted' else '申诉通过，撤销原处罚',
                                 '操作人': '网页管理员'}
                        await self._event_send_template(_gid, _pid, _key, _vars)
                        notified = True
                    except Exception as _exc:
                        self.store.audit('WARN', 'appeals', f"resolve notify failed id={aid}: {type(_exc).__name__}: {str(_exc)[:100]}")
                    return json_response({'ok': True, 'result': res, 'notified': notified})
    async def _auto_approval_request(self, method: str):
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
        else:
            platform_id = str(_query_arg('platform_id') or payload.get('platform_id') or '')
            client = get_qq_client(self.context, platform_id) if platform_id else None
            if client is None:
                return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '需要 platform_id 且平台凭据可用'}})
            else:
                try:
                    if method == 'create':
                        body = payload.get('body')
                        if not isinstance(body, dict):
                            raise ValueError('body 必填')
                        else:
                            data = await client.create_join_approval_strategy(body)
                    else:
                        if method == 'update':
                            sid = str(payload.get('strategy_id') or '')
                            body = payload.get('body')
                            if not sid or not isinstance(body, dict):
                                raise ValueError('strategy_id/body 必填')
                            else:
                                data = await client.update_join_approval_strategy(sid, body)
                        else:
                            if method == 'delete':
                                sid = str(payload.get('strategy_id') or '')
                                if not sid:
                                    raise ValueError('strategy_id 必填')
                                else:
                                    data = await client.delete_join_approval_strategy(sid)
                            else:
                                if method == 'execute':
                                    sid = str(payload.get('strategy_id') or '')
                                    if not sid:
                                        raise ValueError('strategy_id 必填')
                                    else:
                                        data = await client.execute_join_approval_strategy(sid)
                                else:
                                    if method == 'whitelist':
                                        sid = str(payload.get('strategy_id') or '')
                                        body = payload.get('body')
                                        if not sid or not isinstance(body, dict):
                                            raise ValueError('strategy_id/body 必填')
                                        else:
                                            data = await client.update_join_approval_whitelist(sid, body)
                                    else:
                                        raise ValueError('unknown action')
                    # create/update/delete/execute/whitelist 都会改变策略列表，必须立即清审批缓存
                    try:
                        self._approval_cache_clear()
                    except Exception:
                        pass
                    if self.store:
                        self.store.audit('INFO', 'auto_approval', f'{method} ok')
                    return json_response({'ok': True, 'data': data})
                except QQAPIError as exc:
                    return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message, 'retryable': exc.retryable}})
                except Exception as exc:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:120]}})
    async def web_auto_approval_toggle(self):
        """中文说明：QGM2-启停自动审批策略"""
        self._approval_cache_clear()
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                sid = str(payload.get('strategy_id') or '').strip()
                pid = str(payload.get('platform_id') or '').strip()
                if not sid or not pid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'platform_id/strategy_id 必填'}})
                else:
                    client = get_qq_client(self.context, pid)
                    if client is None:
                        return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '平台凭据不可用'}})
                    else:
                        try:
                            data = await client.update_join_approval_strategy(sid, {'is_enable': 'on' if bool(payload.get('enabled')) else 'off'})
                            self.store.audit('INFO', 'auto_approval', f"toggle {sid} enabled={bool(payload.get('enabled'))}")
                            return json_response({'ok': True, 'data': data})
                        except QQAPIError as exc:
                            return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message}})
    async def web_onboarding_get(self):
        """中文说明：QGM2-读取引导状态"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            return json_response({'ok': True, 'onboarding_completed': self.store.get_meta('qgm2_onboarding_completed', '0') == '1', 'migration_notice': self.store.get_meta('qgm2_migration_notice', '0') == '1', 'about_seen': self.store.get_meta('qgm2_about_seen', '0') == '1'})
    async def web_onboarding_set(self):
        """中文说明：QGM2-更新引导状态"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                action = str(payload.get('action') or '').strip()
                mapping = {'complete': 'qgm2_onboarding_completed', 'dismiss': 'qgm2_onboarding_completed', 'migration_notice': 'qgm2_migration_notice', 'about_seen': 'qgm2_about_seen'}
                if action == 'reset':
                    for k in ['qgm2_onboarding_completed', 'qgm2_migration_notice', 'qgm2_about_seen']:
                        self.store.set_meta(k, '0')
                    return json_response({'ok': True, 'reset': True})
                else:
                    key = mapping.get(action)
                    if not key:
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '未知 action'}})
                    else:
                        self.store.set_meta(key, '1')
                        return json_response({'ok': True, 'action': action})
    async def web_config_schema_get(self):
        """中文说明：QGM2-配置schema"""
        try:
            raw = json.loads((PLUGIN_ROOT / '_conf_schema.json').read_text(encoding='utf-8'))
        except Exception as exc:
            return json_response({'ok': False, 'error': {'code': 'INTERNAL_ERROR', 'message': f'读取 schema 失败：{type(exc).__name__}'}})
        return json_response({'ok': True, 'schema': raw, 'settings': self._settings()})
    async def web_about_get(self):
        """中文说明：QGM2-关于"""
        return json_response({'ok': True, 'plugin_name': PLUGIN_NAME, 'version': PLUGIN_VERSION, 'license': 'MIT', 'about_seen': self.store.get_meta('qgm2_about_seen', '0') == '1' if self.store else False})
    async def web_approval_save(self):
        # ***<module>.QQGroupManagerV2.web_approval_save: Failure: Different control flow
        """中文说明：QGM2-新建或修改自动审批策略"""
        self._approval_cache_clear()
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
        else:
            platform_id = str(payload.get('platform_id') or _query_arg('platform_id') or '').strip()
            client = get_qq_client(self.context, platform_id) if platform_id else None
            if client is None:
                return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '需要先选择机器人平台且凭据可用'}})
            else:
                sid = str(payload.get('strategy_id') or '').strip()
                tokens = _split_id_tokens(payload.get('groups') or payload.get('group_ids') or payload.get('group_openids') or '')
                if len(tokens) > 100:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '单个策略最多关联 100 个群'}})
                else:
                    mode = str(payload.get('group_mode') or 'auto').strip()
                    id_mode = False
                    if tokens:
                        all_digits = all((t.isdigit() for t in tokens))
                        any_digits = any((t.isdigit() for t in tokens))
                        if mode == 'id' or (mode == 'auto' and all_digits):
                            if not all_digits:
                                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '群号必须是纯数字；如果填的是群 OpenID 请改成非数字或选择 OpenID 模式'}})
                            else:
                                id_mode = True
                        else:
                            if mode == 'openid':
                                id_mode = False
                            else:
                                if any_digits and (not all_digits):
                                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '群号和群 OpenID 不能混填，请分两次操作或统一格式'}})
                                else:
                                    id_mode = False
                    is_enable = 'on' if payload.get('is_enable', True) else 'off'
                    expire_at = _to_rfc3339(str(payload.get('expire_at') or ''))
                    remark = str(payload.get('remark') or '').strip()[:255]
                    group_op = str(payload.get('group_op') or '').strip()
                    if group_op not in {'del', 'add', ''}:
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '关联群操作只能是保持不变/添加/移除'}})
                    else:
                        try:
                            if sid:
                                body = {'is_enable': is_enable, 'remark': remark}
                                if expire_at:
                                    body['expire_at'] = expire_at
                                if group_op in {'del', 'add'} and tokens:
                                        if id_mode:
                                            body['group_action'] = {'op': group_op, 'group_ids': [int(x) for x in tokens]}
                                        else:
                                            body['group_action'] = {'op': group_op, 'group_openids': tokens}
                                data = await client.update_join_approval_strategy(sid, body)
                                action = '已更新策略'
                                if group_op in {'del', 'add'} and tokens:
                                        action += f"，并{('添加' if group_op == 'add' else '移除')} {len(tokens)} 个群"
                            else:
                                if not tokens:
                                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '至少要选择一个群，或填写一个群号/群 OpenID'}})
                                else:
                                    body = {'is_enable': is_enable, 'remark': remark}
                                    if id_mode:
                                        body['group_ids'] = [int(x) for x in tokens]
                                    else:
                                        body['group_openids'] = tokens
                                    if expire_at:
                                        body['expire_at'] = expire_at
                                    data = await client.create_join_approval_strategy(body)
                                    action = '已创建策略'
                            if self.store:
                                self.store.audit('INFO', 'auto_approval', f"save {action} sid={sid}")
                            return json_response({'ok': True, 'data': data, 'strategy_id': str((data or {}).get('strategy_id') or sid), 'message': action})
                        except QQAPIError as exc:
                            return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message, 'retryable': exc.retryable}})
                        except Exception as exc:
                            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:160]}})
    async def web_approval_whitelist(self):
        """中文说明：QGM2-增删自动审批白名单"""
        self._approval_cache_clear()
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
        else:
            platform_id = str(payload.get('platform_id') or _query_arg('platform_id') or '').strip()
            sid = str(payload.get('strategy_id') or '').strip()
            if not sid:
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请选择要更新白名单的策略'}})
            else:
                client = get_qq_client(self.context, platform_id) if platform_id else None
                if client is None:
                    return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '需要先选择机器人平台且凭据可用'}})
                else:
                    op = str(payload.get('op') or 'add').strip()
                    if op not in {'del', 'add'}:
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '白名单操作只能是添加或移除'}})
                    else:
                        users = _split_id_tokens(payload.get('users') or '')
                        if not users:
                            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '白名单 QQ 号不能为空'}})
                        else:
                            bad = [u for u in users if not u.isdigit()]
                            if bad:
                                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': f"以下不是纯数字 QQ 号：{', '.join(bad[:5])}"}})
                            else:
                                if len(users) > 10000:
                                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '单次最多 10000 个 QQ 号'}})
                                else:
                                    try:
                                        data = await client.update_join_approval_whitelist(sid, {'op': op, 'whitelist_users': users})
                                        if self.store:
                                            self.store.audit('INFO', 'auto_approval', f'whitelist {op} count={len(users)} sid={sid}')
                                        return json_response({'ok': True, 'data': data, 'count': len(users), 'message': f"已{('添加' if op == 'add' else '移除')} {len(users)} 个白名单 QQ 号"})
                                    except QQAPIError as exc:
                                        return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message, 'retryable': exc.retryable}})
                                    except Exception as exc:
                                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:160]}})
    async def web_auto_approval_create(self):
        """中文说明：QGM2-创建自动审批策略"""
        return await self._auto_approval_request('create')
    async def web_auto_approval_update(self):
        """中文说明：QGM2-修改自动审批策略"""
        return await self._auto_approval_request('update')
    async def web_auto_approval_delete(self):
        """中文说明：QGM2-删除自动审批策略"""
        return await self._auto_approval_request('delete')
    async def web_auto_approval_execute(self):
        """中文说明：QGM2-执行自动审批策略"""
        return await self._auto_approval_request('execute')
    async def web_auto_approval_whitelist(self):
        """中文说明：QGM2-更新自动审批白名单"""
        return await self._auto_approval_request('whitelist')
    async def web_penalties_get(self):
        """中文说明：QGM2-处罚记录"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            _gid = str(_query_arg('group_id') or '')
            _rows = self.store.list_penalties(_gid, str(_query_arg('status') or ''))
            from ...core.common import member_display_name
            for _r in _rows:
                _uid = str(_r.get('user_id') or '')
                _mem = None
                try: _mem = self.store.get_member(str(_r.get('group_id') or _gid), _uid)
                except Exception: _mem = None
                _r['member_name'] = member_display_name(_mem, _uid)
            return json_response({'ok': True, 'penalties': _rows})
    async def web_verdict_detail(self):
        """中文说明：QGM2-判定详情"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        try:
            vid = int(_query_arg('id') or 0)
        except Exception:
            vid = 0
        row = self.store.get_verdict(vid)
        if not row:
            return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '记录不存在'}})
        else:
            return json_response({'ok': True, 'verdict': row})
    async def web_verdicts_clear(self):
        """中文说明：QGM2-清空判定记录"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict) or payload.get('confirm') is not True:
                return json_response({'ok': False, 'error': {'code': 'CONFIRM_REQUIRED', 'message': '清空记录需要 confirm=true'}})
            else:
                group_id = str(payload.get('group_id') or '').strip()
                if not group_id:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
                else:
                    n = self.store.clear_verdicts(group_id)
                    self.store.audit('INFO', 'verdicts', f'clear group={group_id[:8]} count={n}')
                    return json_response({'ok': True, 'cleared': n})
    async def web_verdicts_export(self):
        """中文说明：QGM2-导出判定记录"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            group_id = str(_query_arg('group_id') or '')
            try:
                limit = int(_query_arg('limit') or 200)
            except Exception:
                limit = 200
            return json_response({'ok': True, 'verdicts': self.store.recent_verdicts(group_id, limit)})
    async def web_rules_transfer(self):
        """中文说明：QGM2-复制群规到其他群"""
        if self.store is None or self.rules is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                src = str(payload.get('group_id') or '').strip()
                targets = payload.get('target_group_ids')
                if targets is None and payload.get('target_group_id'):
                        targets = [payload.get('target_group_id')]
                if not src or not isinstance(targets, list) or (not targets):
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/target_group_ids 必填'}})
                else:
                    rows = self.rules.list(src, enabled_only=False)
                    if not rows:
                        return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '源群没有群规'}})
                    else:
                        mode = str(payload.get('mode') or 'append')
                        copied = {}
                        for raw_t in targets[:20]:
                            tgt = str(raw_t or '').strip()
                            if not tgt or tgt == src:
                                continue
                            else:
                                if mode == 'replace':
                                    self.rules.clear(tgt)
                                existing = {str(r.get('content') or '') for r in self.rules.list(tgt, enabled_only=False)}
                                n = 0
                                for r in rows:
                                    content = str(r.get('content') or '')
                                    if not content or (mode != 'replace' and content in existing):
                                        continue
                                    else:
                                        self.rules.add(tgt, content, str(r.get('severity') or 'normal'), int(r.get('mute_minutes') or 0))
                                        n += 1
                                copied[tgt] = n
                        self.store.audit('INFO', 'rules', f'transfer from={src[:8]} targets={len(copied)}')
                        return json_response({'ok': True, 'copied': copied})
    async def web_lexicons_toggle(self):
        """中文说明：QGM2-启用/停用词库"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                name = str(payload.get('name') or '').strip()
                enabled = bool(payload.get('enabled', True))
                if not name:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'name 必填'}})
                else:
                    if not self.store.set_lexicon_enabled(name, enabled):
                        return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '词库不存在'}})
                    else:
                        return json_response({'ok': True, 'name': name, 'enabled': enabled})
    async def web_lexicons_rename(self):
        """中文说明：QGM2-重命名词库"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                old = str(payload.get('old') or '').strip()
                new = str(payload.get('new') or '').strip()
                if not old or not new:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'old/new 必填'}})
                else:
                    if not self.store.rename_lexicon(old, new):
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '重命名失败（不存在或重名）'}})
                    else:
                        return json_response({'ok': True, 'old': old, 'new': new})
    async def web_lexicons_export(self):
        """中文说明：QGM2-导出词库"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            name = str(_query_arg('name') or '').strip()
            row = self.store.get_lexicon(name) if name else None
            if not row:
                return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '词库不存在'}})
            else:
                data = row.get('data') or {}
                words = data.get('words') or []
                patterns = data.get('patterns') or []
                return json_response({'ok': True, 'name': name, 'words': words, 'patterns': patterns, 'lexicon': canonical_lexicon_json(row)})
    async def web_lexicons_export_all(self):
        """中文说明：QGM2-导出全部词库JSON"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            rows = self.store.list_lexicons(include_entries=True)
            return json_response({'ok': True, 'lexicons': [canonical_lexicon_json(r) for r in rows]})
    async def web_lexicons_test(self):
        """中文说明：QGM2-词库命中测试"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                text = str(payload.get('text') or '')
                kws = self.lexicons.keywords_for_group(gid) if self.lexicons and gid else []
                pats = self.lexicons.patterns_for_group(gid) if self.lexicons and gid else []
                res = self.moderation.evaluate(gid, text, kws, patterns=pats, enable_keyword=True, enable_model=False) if self.moderation else {}
                return json_response({'ok': True, 'result': res.get('result'), 'matched': res.get('matched') or []})
    async def web_members_delete(self):
        """中文说明：QGM2-删除成员档案"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                openid = str(payload.get('openid') or '').strip()
                if not gid or not openid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/openid 必填'}})
                else:
                    ok = self.store.delete_member(gid, openid)
                    if ok:
                        self.store.audit('INFO', 'web/members', f'delete tail={openid[(-6):]}')
                    return json_response({'ok': ok, 'deleted': ok})
    async def web_members_import(self):
        """中文说明：QGM2-批量导入成员"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                text = str(payload.get('text') or '')
                if not gid or not text.strip():
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/text 必填'}})
                else:
                    imported = 0
                    skipped = 0
                    for line in text.splitlines()[:1000]:
                        line = line.strip()
                        if not line:
                            continue
                        else:
                            parts = [p.strip() for p in re.split('[,，\t]', line)]
                            openid = parts[0] if parts else ''
                            if not openid:
                                skipped += 1
                                continue
                            else:
                                username = parts[1] if len(parts) > 1 else ''
                                note = parts[2] if len(parts) > 2 else ''
                                if self.members is not None:
                                    self.members.seen(gid, openid, username, username)
                                else:
                                    if self.store.get_member(gid, openid) is None:
                                        self.store.upsert_member_seen(gid, openid, username, username)
                                if note:
                                    self.store.update_member_fields(gid, openid, note=note)
                                imported += 1
                    self.store.audit('INFO', 'web/members', f'import count={imported}')
                    return json_response({'ok': True, 'imported': imported, 'skipped': skipped})
    async def web_group_purge(self):
        """中文说明：QGM2-清理整群数据"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict) or payload.get('confirm') is not True:
                return json_response({'ok': False, 'error': {'code': 'CONFIRM_REQUIRED', 'message': '清理整群数据需要 confirm=true'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                if not gid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
                else:
                    counts = self.store.purge_group(gid)
                    self.store.audit('INFO', 'web/groups', f'purge group={gid[:8]} total={sum(counts.values())}')
                    return json_response({'ok': True, 'counts': counts})
    async def web_group_refresh_name(self):
        """中文说明：QGM2-刷新群名"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                if not gid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
                else:
                    row = self.store.get_group(gid) or {}
                    pid = str(payload.get('platform_id') or row.get('platform_id') or '')
                    client = get_qq_client(self.context, pid) if pid else None
                    if client is None:
                        return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '平台凭据不可用'}})
                    else:
                        try:
                            info = await client.get_group_info(gid)
                        except QQAPIError as exc:
                            return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message}})
                        name = str(info.get('group_name') or '').strip()
                        owner = extract_group_owner(info)
                        if owner:
                            self.store.set_group_owner(gid, owner)
                        if name:
                            old_remote = str(row.get('remote_name') or '').strip(); old_alias = str(row.get('alias') or '').strip()
                            self.store.set_group_remote_name(gid, name)
                            # 手动刷新群名：别名空或仍是旧自动群名时同步更新；不覆盖人工自定义别名
                            if not old_alias or old_alias == old_remote:
                                self.store.rename_group(gid, name)
                        return json_response({'ok': True, 'group_name': name, 'owner_openid': owner, 'info': info})
    async def web_todo_list(self):
        """中文说明：QGM2-待办队列列表"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            gid = str(_query_arg('group_id') or '').strip()
            try:
                limit = int(_query_arg('limit') or 100)
            except Exception:
                limit = 100
            rows = self.store.list_pending_verdicts(gid, limit)
            from ...core.common import member_display_name
            for _r in rows:
                _uid = str(_r.get('user_id') or '')
                _mem = None
                try: _mem = self.store.get_member(gid, _uid)
                except Exception: _mem = None
                _r['member_name'] = member_display_name(_mem, str(_r.get('target_name') or '')) if not (_mem or {}).get('username') else str((_mem or {}).get('username') or '')
                if not (_mem or {}).get('username') and (_mem or {}).get('group_nickname'):
                    _r['member_name'] = str((_mem or {}).get('group_nickname'))
                if not _r.get('member_name'):
                    _r['member_name'] = str(_r.get('target_name') or _uid or '-')
            return json_response({'ok': True, 'items': rows, 'total': len(rows)})
    async def web_todo_resolve(self):
        """中文说明：QGM2-处理待办项"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict) or payload.get('confirm') is not True:
                return json_response({'ok': False, 'error': {'code': 'CONFIRM_REQUIRED', 'message': '处理待办需要 confirm=true'}})
            else:
                try:
                    vid = int(payload.get('id') or 0)
                except Exception:
                    vid = 0
                action = str(payload.get('action') or '').strip().lower()
                if vid <= 0 or action not in {'recall', 'mute', 'recall_mute', 'dismiss', 'notice'}:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'id 或 action 无效'}})
                else:
                    verdict = self.store.get_verdict(vid)
                    if not verdict:
                        return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '待办记录不存在'}})
                    else:
                        gid = str(verdict.get('group_id') or '')
                        if action == 'dismiss':
                            self.store.update_verdict_fields(vid, action='dismissed', executed=0, skipped_reason='manual_dismiss')
                            self.store.audit('INFO', 'todo', f'dismiss verdict={vid}')
                            return json_response({'ok': True, 'id': vid, 'action': 'dismiss', 'message': '已忽略该待办'})
                        else:
                            cfg = self.store.all_group_settings(gid)
                            uid = str(verdict.get('user_id') or '')
                            mid = str(verdict.get('msg_id') or '')
                            client = self._qq_client_for_group(gid)
                            if client is None:
                                return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '无法获取该群的机器人凭据'}})
                            else:
                                try:
                                    minutes = int(payload.get('minutes') or cfg.get('mute_minutes') or 10)
                                    minutes = max(1, min(minutes, 43200))
                                    recalled = False
                                    muted = False
                                    warned = False
                                    reason = str(verdict.get('reason') or '')
                                    variables = await self._with_bot_vars({'_uid': uid, 'user': str(verdict.get('target_name') or uid), 'group': gid, 'rule': reason or '待办人工处理', 'duration': minutes if action in {'recall_mute', 'mute'} else '未禁言', 'action': action, 'reason': reason, 'count': 1}, '', gid)
                                    if action == 'notice':
                                        tpl = self.store.resolve_template('msg_mod_warn', gid)
                                        variables = self._with_group_vars(variables, gid)
                                        text = render_variables(tpl.get('content', ''), variables)
                                        await client.send_group_message(gid, text)
                                        warned = True
                                    if action in {'recall_mute', 'recall'}:
                                        if not mid:
                                            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '该记录没有原始消息 ID，无法撤回'}})
                                        else:
                                            await client.delete_message(gid, mid)
                                            recalled = True
                                            if self.penalties:
                                                self.penalties.record(gid, uid, 'recall', target_id=mid, verdict_id=vid)
                                    if action in {'mute', 'recall_mute'}:
                                        if not uid:
                                            return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '该记录没有目标成员，无法禁言'}})
                                        else:
                                            expire = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).strftime('%Y-%m-%dT%H:%M:%S+00:00')
                                            await client.restrict_chat_setting(gid, uid, op='add', mute_expire_at=expire)
                                            muted = True
                                            if self.penalties:
                                                self.penalties.record(gid, uid, 'mute', reason=f'{minutes}min', verdict_id=vid)
                                    ban_sec = minutes * 60 if muted else 0
                                    self.store.update_verdict_fields(vid, action=action, executed=1, dry_run=0, ban_seconds=ban_sec, skipped_reason=f'manual_{action}')
                                    _tname = str(verdict.get('target_name') or uid)
                                    _act_cn = L_ACTION_CN.get(action, action)
                                    _dur_txt = f'（{minutes} 分钟）' if muted else ''
                                    if action in {'mute', 'recall_mute', 'recall'}:
                                        _vars = {'成员': _tname, 'user': _tname, '记录ID': str(vid), '动作': _act_cn,
                                                 '时长': f'{minutes} 分钟' if muted else '未禁言', '时长文本': _dur_txt,
                                                 '原因': reason or '人工复核', '管理员': '网页管理员', 'minutes': minutes}
                                        try:
                                            await self._send_client_template(client, gid, 'msg_todo_resolved', _vars)
                                        except Exception as exc:
                                            self._log('WARN', 'todo', f'todo resolved notify failed error={type(exc).__name__}: {str(exc)[:100]}', op='resolve', result='failed')
                                    self.store.audit('INFO', 'todo', f'resolve verdict={vid} action={action} minutes={(minutes if muted else 0)}',
                                                     actor='网页管理员', group=gid, action='人工复核：' + _act_cn,
                                                     content=f'复核记录 #{vid}：对 {_tname} 执行 {_act_cn}{_dur_txt}', result='成功')
                                    self._log('INFO', 'todo', f'resolve verdict={vid} action={action} recalled={recalled} muted={muted}', op='resolve', result='ok')
                                    _api_msg = f'已对 {_tname} 执行：{_act_cn}{_dur_txt}（记录 #{vid}）'
                                    return json_response({'ok': True, 'id': vid, 'action': action, 'message': _api_msg})
                                except QQAPIError as exc:
                                    return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message, 'retryable': exc.retryable}})
                                except Exception as exc:
                                    return json_response({'ok': False, 'error': {'code': 'INTERNAL_ERROR', 'message': f'处理失败：{type(exc).__name__}'}})
    async def web_verdicts_prune(self):
        """中文说明：QGM2-裁剪判定记录"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                try:
                    days = int(payload.get('keep_days') or self._settings().get('verdict_retention_days') or 30)
                    days = max(1, min(days, 3650))
                    n = self.store.prune_old_verdicts(days)
                    if payload.get('max_records') is not None:
                        n += self.store.trim_verdicts(int(payload.get('max_records') or 0))
                except Exception as exc:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:120]}})
                self.store.audit('INFO', 'verdicts', f'prune keep_days={days} removed={n}')
                return json_response({'ok': True, 'removed': n})
    async def web_data_repair(self):
        """中文说明：QGM2-数据修复"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            res = run_repair(self.store, self.data_dir, log_buffer=getattr(self, 'log_buffer', None), day_log=getattr(self, 'day_log', None), evidence=getattr(self, 'evidence', None))
            _after = res.get('after') or []
            _remaining = [{'code': c.get('code'), 'title': c.get('title'), 'status': c.get('status'),
                           'detail': c.get('detail'), 'action': c.get('action')}
                          for c in _after if str(c.get('status') or '').lower() != 'ok']
            self.store.audit('INFO', 'maintenance', f"repair ok={res.get('ok')} actions={len(res.get('actions') or [])} remaining={len(_remaining)}")
            return json_response({'ok': True, 'repaired': bool(res.get('ok')), 'repair': res, 'after': _after,
                                  'remaining_bad': _remaining})
    async def web_backup_restore(self):
        """中文说明：QGM2-恢复备份"""
        if self.store is None: return json_response({"ok": False, "error": {"code": "SQLITE_UNAVAILABLE", "message": "当前为维护模式"}})
        payload = await request.json(default={})
        if not isinstance(payload, dict) or payload.get("confirm") is not True:
            return json_response({"ok": False, "error": {"code": "CONFIRM_REQUIRED", "message": "恢复备份需要 confirm=true"}})
        name = str(payload.get("name") or "")
        try:
            res = restore_sqlite(self.store, Path(self.data_dir) / "backups", name)
            self.store.audit("INFO", "backup", f"web restore {name}")
            return json_response({"ok": True, **res})
        except FileNotFoundError:
            return json_response({"ok": False, "error": {"code": "NOT_FOUND", "message": "备份不存在"}})
        except ValueError as exc:
            return json_response({"ok": False, "error": {"code": "VALIDATION_FAILED", "message": str(exc)[:120]}})
    async def web_evidence_list(self):
        """中文说明：QGM2-图片证据列表"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            gid = str(_query_arg('group_id') or '')
            try:
                vid = int(_query_arg('verdict_id') or 0)
                limit = int(_query_arg('limit') or 50)
            except Exception:
                vid, limit = (0, 50)
            rows = self.store.list_evidence(gid, vid, limit)
            out = []
            for idx, row in enumerate(rows):
                item = dict(row)
                if idx < 4 and self.evidence is not None and (int(row.get('size') or 0) <= 524288):
                            try:
                                p = self.evidence._resolve_inside(row['rel_path'])
                                if p.is_file() and (not p.is_symlink()):
                                        item['data_url'] = 'data:' + str(row.get('mime') or 'image/jpeg') + ';base64,' + base64.b64encode(p.read_bytes()).decode('ascii')
                            except Exception:
                                pass
                out.append(item)
            return json_response({'ok': True, 'evidence': out})
    async def web_evidence_save(self):
        """中文说明：QGM2-保存图片证据"""
        if self.store is None or self.evidence is None:
            return json_response({"ok": False, "error": {"code": "SQLITE_UNAVAILABLE", "message": "当前为维护模式"}})
        payload = await request.json(default={})
        if not isinstance(payload, dict):
            return json_response({"ok": False, "error": {"code": "VALIDATION_FAILED", "message": "请求体必须是对象"}})
        group_id = str(payload.get("group_id") or ""); mime = str(payload.get("mime") or "")
        b64 = str(payload.get("data_base64") or "")
        if not group_id or not mime or not b64:
            return json_response({"ok": False, "error": {"code": "VALIDATION_FAILED", "message": "group_id/mime/data_base64 必填"}})
        if len(b64) > (20 * 1024 * 1024 * 4 // 3) + 1024:
            return json_response({"ok": False, "error": {"code": "VALIDATION_FAILED", "message": "图片过大"}})
        try:
            raw = base64.b64decode(b64, validate=True)
            info = self.evidence.save(group_id, raw, mime, int(payload.get("verdict_id") or 0))
            self.store.audit("INFO", "evidence", f"save group={group_id[:8]} size={len(raw)}")
            return json_response({"ok": True, **info})
        except Exception as exc:
            return json_response({"ok": False, "error": {"code": "VALIDATION_FAILED", "message": str(exc)[:120]}})
    async def web_templates_preview(self):
        """中文说明：QGM2-模板预览"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                group_id = str(payload.get('group_id') or '')
                key = str(payload.get('key') or '')
                variables = payload.get('variables') if isinstance(payload.get('variables'), dict) else {}
                if not key:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'key 必填'}})
                else:
                    try:
                        row = self.store.resolve_template(key, group_id)
                        override = payload.get('content')
                        if override is not None:
                            kind = str(payload.get('type') or row.get('type') or 'text')
                            checks = validate_template_fields(kind, str(override), row.get('image') or {})
                            row = {**row, 'type': checks['type'], 'content': checks['content']}
                        preview = expand_message_modules(row.get('content', ''), variables, markdown=(str(row.get('type') or 'text') == 'markdown'))
                        preview = render_variables(preview, variables)
                        return json_response({'ok': True, 'template': row, 'preview': preview})
                    except KeyError:
                        return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '未知模板键'}})
                    except ValueError as exc:
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:120]}})
    async def web_group_rename(self):
        """中文说明：QGM2-群备注"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '')
                alias = str(payload.get('alias') or '')
                if not gid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
                else:
                    self.store.ensure_group(gid)
                    self.store.rename_group(gid, alias)
                    self.store.audit('INFO', 'web/groups', f'rename tail={gid[(-6):]} len={len(alias)}')
                    return json_response({'ok': True, 'group': self.store.get_group(gid)})
    async def web_members_mark_left(self):
        """中文说明：QGM2-标记成员退群"""
        if self.store is None or self.members is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                uid = str(payload.get('openid') or '').strip()
                if not gid or not uid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/openid 必填'}})
                else:
                    ok = self.members.mark_left(gid, uid)
                    if ok:
                        self.store.audit('INFO', 'web/members', f'mark_left tail={uid[(-6):]}')
                    return json_response({'ok': bool(ok)})
    async def web_members_clear_left(self):
        """中文说明：QGM2-清理已退群成员"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict) or payload.get('confirm') is not True:
                return json_response({'ok': False, 'error': {'code': 'CONFIRM_REQUIRED', 'message': '清理已退群成员需要 confirm=true'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                if not gid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
                else:
                    n = self.store.clear_left_members(gid)
                    self.store.audit('INFO', 'web/members', f'clear_left group={gid[:8]} count={n}')
                    return json_response({'ok': True, 'removed': n})
    async def web_group_settings_reset(self):
        """中文说明：QGM2-重置群设置继承"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict) or payload.get('confirm') is not True:
                return json_response({'ok': False, 'error': {'code': 'CONFIRM_REQUIRED', 'message': '重置群设置需要 confirm=true'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                if not gid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
                else:
                    n = self.store.clear_group_settings(gid)
                    self.store.audit('INFO', 'web/group_settings', f'reset group={gid[:8]} count={n}')
                    return json_response({'ok': True, 'removed': n})
    async def web_members_rejoin_get(self):
        """中文说明：QGM2-多次退群文案"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            gid = str(_query_arg('group_id') or '').strip()
            if not gid:
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
            else:
                prefs = self.store.get_group_setting(gid, 'member_group_prefs', {}) or {}
                stored = self.store.all_group_settings(gid)
                val = bool(stored.get('rejoin_notify')) if 'rejoin_notify' in stored else bool(prefs.get('rejoin_copy', True))
                return json_response({'ok': True, 'group_id': gid, 'rejoin_copy': val, 'rejoin_notify': val})
    async def web_members_rejoin_set(self):
        """中文说明：QGM2-保存多次退群文案"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                enabled = payload.get('enabled')
                if not gid or not isinstance(enabled, bool):
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/enabled 必填'}})
                else:
                    prefs = self.store.get_group_setting(gid, 'member_group_prefs', {}) or {}
                    if not isinstance(prefs, dict):
                        prefs = {}
                    prefs['rejoin_copy'] = enabled
                    self.store.set_group_setting(gid, 'member_group_prefs', prefs)
                    self.store.set_group_setting(gid, 'rejoin_notify', enabled)
                    self.store.audit('INFO', 'members', f'rejoin_copy group={gid[:8]} enabled={enabled}')
                    return json_response({'ok': True, 'group_id': gid, 'rejoin_copy': enabled, 'rejoin_notify': enabled})
    async def web_group_info(self):
        """中文说明：QGM2-群信息"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            gid = str(_query_arg('group_id') or '')
            client = self._qq_client_for_group(gid)
            if client is None:
                return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '需要群 platform_id 与平台凭据'}})
            else:
                try:
                    data = await client.get_group_info(gid)
                    if not isinstance(data, dict):
                        data = {}
                    name = str(data.get('group_name') or data.get('name') or '').strip()
                    owner = extract_group_owner(data)
                    if self.store is not None:
                        if owner:
                            self.store.set_group_owner(gid, owner)
                        if name:
                            grp = self.store.get_group(gid) or {}
                            old_remote = str(grp.get('remote_name') or '').strip(); old_alias = str(grp.get('alias') or '').strip()
                            self.store.set_group_remote_name(gid, name)
                            if not old_alias or old_alias == old_remote:
                                self.store.rename_group(gid, name)
                    return json_response({'ok': True, 'data': data, 'owner_openid': owner})
                except QQAPIError as exc:
                    return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message, 'retryable': exc.retryable}})
    async def web_bot_info(self):
        """中文说明：QGM2-机器人信息"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            gid = str(_query_arg('group_id') or '').strip()
            pid = str(_query_arg('platform_id') or '').strip()
            if not pid and gid:
                    grp = self.store.get_group(gid) or {}
                    pid = str(grp.get('platform_id') or '')
            client = get_qq_client(self.context, pid) if pid else None
            if client is None:
                return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '无法获取 QQ 官机凭据'}})
            else:
                try:
                    data = await client.get_bot_info()
                    if not isinstance(data, dict):
                        data = {}
                    name = str(data.get('username') or data.get('name') or '')
                    if pid and name:
                            self.store.set_meta('bot_meta:' + pid, json.dumps({'name': name, 'avatar': data.get('avatar') or '', 'updated_at': time.time()}, ensure_ascii=False))
                    return json_response({'ok': True, 'data': data})
                except QQAPIError as exc:
                    return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message}})
                except Exception as exc:
                    return json_response({'ok': False, 'error': {'code': 'INTERNAL_ERROR', 'message': type(exc).__name__ + ': ' + str(exc)[:80]}})
    async def web_members_sync(self):
        """中文说明：QGM2-同步官方成员"""
        if self.store is None or self.members is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                client = self._qq_client_for_group(gid)
                if client is None:
                    return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '无法获取 QQ 官机凭据'}})
                else:
                    try:
                        rows = await client.list_group_members(gid)
                        n = 0
                        for r in rows:
                            oid = str(r.get('member_openid') or '')
                            uname = str(r.get('username') or r.get('nickname') or '')
                            if oid:
                                self.members.store.upsert_member_seen(gid, oid, uname, '')
                                n += 1
                        self.store.audit('INFO', 'members', f'sync official group={gid[:8]} count={n}')
                        return json_response({'ok': True, 'count': n})
                    except QQAPIError as exc:
                        return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message}})
                    except Exception as exc:
                        return json_response({'ok': False, 'error': {'code': 'INTERNAL_ERROR', 'message': type(exc).__name__ + ': ' + str(exc)[:80]}})
    async def web_member_refresh(self):
        """中文说明：QGM2-刷新成员资料"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                uid = str(payload.get('openid') or '').strip()
                client = self._qq_client_for_group(gid)
                if not gid or not uid or client is None:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/openid/凭据不可用'}})
                else:
                    try:
                        data = await client.get_group_member(gid, uid)
                        if not isinstance(data, dict):
                            data = {}
                        uname = str(data.get('username') or data.get('nickname') or '')
                        if uname:
                            self.store.update_member_username(gid, uid, uname)
                        return json_response({'ok': True, 'data': data})
                    except QQAPIError as exc:
                        return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message}})
                    except Exception as exc:
                        return json_response({'ok': False, 'error': {'code': 'INTERNAL_ERROR', 'message': type(exc).__name__ + ': ' + str(exc)[:80]}})
    async def web_group_bot_state(self):
        """中文说明：QGM2-机器人状态"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            gid = str(_query_arg('group_id') or '')
            client = self._qq_client_for_group(gid)
            if client is None:
                return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '需要群 platform_id 与平台凭据'}})
            try:
                return json_response({'ok': True, 'data': await client.get_bot_state(gid)})
            except QQAPIError as exc:
                return json_response({'ok': False, 'error': {'code': str(exc.code), 'message': exc.message, 'retryable': exc.retryable}})
    async def web_group_context(self):
        """中文说明：QGM2-群上下文"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            gid = str(_query_arg('group_id') or '').strip()
            if not gid:
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
            else:
                row = self.store.get_group(gid) or {'group_id': gid, 'alias': '', 'enabled': 1, 'platform_id': ''}
                return json_response({'ok': True, 'context': {'group_id': gid, 'alias': row.get('alias', ''), 'enabled': bool(row.get('enabled', 1)), 'platform_id': row.get('platform_id', ''), 'members': self.store.member_stats(gid), 'settings_count': len(self.store.all_group_settings(gid)), 'templates_available': len(DEFAULT_TEMPLATES)}})
    async def web_audit_log(self):
        """中文说明：QGM2-审计日志"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        try:
            limit = int(_query_arg('limit') or 100)
            offset = int(_query_arg('offset') or 0)
        except Exception:
            limit, offset = (100, 0)
        level = str(_query_arg('level') or '').upper()
        category = str(_query_arg('category') or '')
        q = str(_query_arg('q') or '')
        date = str(_query_arg('date') or '').strip()
        if level or category or q or date or offset:
            rows = self.store.search_audit(level, category, q, limit, offset, date)
            total = self.store.count_audit(level, category, q, date)
        else:
            rows = self.store.recent_audit(limit)
            total = self.store.count_audit('', '', '', '')
        return json_response({'ok': True, 'audit': rows, 'total': total})
    async def web_audit_log_delete(self):
        """中文说明：QGM2-删除单条审计记录"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict) or payload.get('confirm') is not True:
                return json_response({'ok': False, 'error': {'code': 'CONFIRM_REQUIRED', 'message': '删除审计记录需要 confirm=true'}})
            try:
                aid = int(payload.get('id') or 0)
            except Exception:
                aid = 0
            if aid <= 0:
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'id 必须是正整数'}})
            else:
                if not self.store.delete_audit(aid):
                    return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '审计记录不存在'}})
                else:
                    self._log('INFO', 'audit', f'delete id={aid}', op='delete', result='ok')
                    return json_response({'ok': True, 'deleted': aid})
    async def web_audit_log_clear(self):
        """中文说明：QGM2-按筛选或全部清理审计日志"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict) or payload.get('confirm') is not True:
                return json_response({'ok': False, 'error': {'code': 'CONFIRM_REQUIRED', 'message': '清理审计日志需要 confirm=true'}})
            else:
                all_flag = payload.get('all') is True
                level = str(payload.get('level') or '').upper()
                category = str(payload.get('category') or '')
                q = str(payload.get('q') or '')
                date = str(payload.get('date') or '').strip()
                if not all_flag and (not level) and (not category) and (not q) and (not date):
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请提供筛选条件，或传 all=true 清空全部'}})
                else:
                    n = self.store.clear_audit(level=level, category=category, q=q, date=date, all=all_flag)
                    summary = f"all={all_flag} level={level or '-'} category={category or '-'} q={q or '-'} date={date or '-'}"
                    self.store.audit('INFO', 'audit', f'clear count={n} {summary}'[:480])
                    self._log('INFO', 'audit', f'clear count={n} {summary}', op='clear', result='ok')
                    return json_response({'ok': True, 'cleared': n, 'message': f'已清理 {n} 条审计记录'})
    async def web_rules_delete(self):
        """中文说明：QGM2-删除群规"""
        if self.store is None or self.rules is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                try:
                    rid = int(payload.get('id') or 0)
                except Exception:
                    rid = 0
                if not gid or not rid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/id 必填'}})
                else:
                    if not self.rules.delete(gid, rid):
                        return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '规则不存在'}})
                    else:
                        self.store.audit('INFO', 'web/rules', f'delete group={gid[:8]} id={rid}')
                        return json_response({'ok': True})
    async def web_rules_clear(self):
        """中文说明：QGM2-清空群规"""
        if self.store is None or self.rules is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict) or payload.get('confirm') is not True:
                return json_response({'ok': False, 'error': {'code': 'CONFIRM_REQUIRED', 'message': '清空群规需要 confirm=true'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                if not gid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
                else:
                    n = self.rules.clear(gid)
                    self.store.audit('INFO', 'web/rules', f'clear group={gid[:8]} count={n}')
                    return json_response({'ok': True, 'cleared': n})
    async def web_penalties_revoke(self):
        """中文说明：QGM2-撤销禁言处罚"""
        if self.store is None or self.penalties is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            try:
                pid = int(payload.get('id') or 0)
            except Exception:
                pid = 0
            row = self.store.get_penalty(pid) if pid else None
            if not row:
                return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '处罚记录不存在'}})
            else:
                if row.get('status') != 'active':
                    return json_response({'ok': False, 'error': {'code': 'CONFLICT', 'message': '处罚已不是 active'}})
                else:
                    if row.get('action_type') != 'mute':
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '只有禁言处罚支持自动撤销'}})
                    else:
                        client = self._qq_client_for_group(str(row.get('group_id') or ''))
                        if client is None:
                            return json_response({'ok': False, 'error': {'code': 'CREDENTIALS_UNAVAILABLE', 'message': '无法获取 QQ 官机凭据'}})
                        else:
                            try:
                                await client.restrict_chat_setting(str(row.get('group_id') or ''), str(row.get('user_id') or ''), op='del')
                                ok = self.penalties.mark_revoked(pid, str(payload.get('revoked_by') or 'webui'), str(payload.get('reason') or 'webui'))
                                if ok:
                                    self.store.audit('INFO', 'penalties', f'revoke id={pid}')
                                return json_response({'ok': bool(ok)})
                            except Exception as exc:
                                return json_response({'ok': False, 'error': {'code': 'QQ_API_ERROR', 'message': type(exc).__name__}})
    async def web_rules_update(self):
        """中文说明：QGM2-更新群规"""
        if self.store is None or self.rules is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                try:
                    rid = int(payload.get('id') or 0)
                except Exception:
                    rid = 0
                if not gid or not rid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/id 必填'}})
                else:
                    fields = {k: payload[k] for k in ['content', 'severity', 'mute_minutes', 'enabled'] if k in payload}
                    if not self.rules.update(gid, rid, **fields):
                        return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '规则不存在或未更新'}})
                    else:
                        self.store.audit('INFO', 'web/rules', f'update group={gid[:8]} id={rid}')
                        return json_response({'ok': True, 'rules': self.rules.list(gid, enabled_only=False)})
    async def _fetch_upstream_lexicon(self) -> tuple[bool, object]:
        if self.store is None or self.lexicons is None:
            return (False, '当前为维护模式')
        else:
            cfg = self._settings()
            url = str(cfg.get('lexicon_upstream_url') or '').strip()
            mirror = str(cfg.get('lexicon_upstream_mirror') or '').strip()
            if not url:
                return (False, '请先在全局设置填写词库上游地址')
            else:
                candidates = [mirror, url] if bool(cfg.get('lexicon_upstream_force_mirror', False)) and mirror else [url, mirror]
                last = ''
                for u in candidates:
                    if not u:
                        continue
                    else:
                        try:
                            data, _mime = await download_media(u, max_bytes=2097152, allow_http=True)
                            doc = json.loads(data.decode('utf-8', 'ignore'))
                            if isinstance(doc, list):
                                words = doc
                                name = ''
                            else:
                                if isinstance(doc, dict):
                                    words = doc.get('words') or (doc.get('data') or {}).get('words') or []
                                    name = str(doc.get('name') or '')
                                else:
                                    raise ValueError('invalid lexicon json')
                            if not isinstance(words, list) or not words:
                                raise ValueError('empty words')
                            else:
                                if not name:
                                    name = Path(u.split('?', 1)[0]).stem or 'upstream'
                                enabled = bool(cfg.get('lexicon_upstream_auto_enable', False))
                                self.lexicons.upsert_keywords(name, [str(w) for w in words], enabled=enabled)
                                self.store.audit('INFO', 'lexicons', f'upstream import name={name} count={len(words)}')
                                return (True, {'name': name, 'count': len(words), 'enabled': enabled})
                        except Exception as exc:
                            last = type(exc).__name__
                return (False, f"上游获取失败（{last or 'unknown'}）")
    async def web_lexicons_upstream(self):
        """中文说明：QGM2-从上游获取词库"""
        if self.store is None or self.lexicons is None:
            return json_response({"ok": False, "error": {"code": "SQLITE_UNAVAILABLE", "message": "当前为维护模式"}})
        ok, info = await self._fetch_upstream_lexicon()
        if not ok:
            code = "VALIDATION_FAILED" if isinstance(info, str) and "先" in info else "DOWNLOAD_FAILED"
            return json_response({"ok": False, "error": {"code": code, "message": str(info)}})
        return json_response({"ok": True, **info})
    async def web_lexicons_delete(self):
        """中文说明：QGM2-删除词库"""
        if self.store is None or self.lexicons is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict) or not str(payload.get('name') or '').strip():
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'name 必填'}})
            else:
                name = str(payload.get('name') or '').strip()
                if not self.lexicons.delete(name):
                    return json_response({'ok': False, 'error': {'code': 'NOT_FOUND', 'message': '词库不存在'}})
                else:
                    self.store.audit('INFO', 'web/lexicons', f'delete {name}')
                    return json_response({'ok': True})
    async def web_templates_preview_image(self):
        """中文说明：QGM2-图片模板预览"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                image = payload.get('image') or {}
                variables = payload.get('variables') or {}
                if not image and payload.get('key'):
                        try:
                            row = self.store.resolve_template(str(payload.get('key')), str(payload.get('group_id') or ''))
                            image = row.get('image') or {}
                        except Exception:
                            image = {}
                try:
                    src = await self._resolve_template_image(image, variables if isinstance(variables, dict) else {})
                except Exception as exc:
                    return json_response({'ok': False, 'error': {'code': 'PREVIEW_FAILED', 'message': f'图片预览失败：{str(exc)[:160]}'}})
                preview_url = src
                if not src.startswith(('http://', 'https://', 'data:')):
                    try:
                        fp = Path(src)
                        data = fp.read_bytes()
                        if len(data) > 2097152:
                            return json_response({'ok': False, 'error': {'code': 'PREVIEW_TOO_LARGE', 'message': '预览图片超过 2MB，请直接发送查看'}})
                        else:
                            ext = fp.suffix.lower()
                            mime = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.gif': 'image/gif', '.bmp': 'image/bmp'}.get(ext, 'image/png')
                            preview_url = f'data:{mime};base64,{base64.b64encode(data).decode()}'
                    except Exception as exc:
                        return json_response({'ok': False, 'error': {'code': 'PREVIEW_FAILED', 'message': f'读取预览图片失败：{type(exc).__name__}'}})
                return json_response({'ok': True, 'preview_url': preview_url, 'source': str(image.get('source') or 'url')})
    async def web_templates_reset(self):
        """中文说明：QGM2-恢复默认模板"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                scope = str(payload.get('scope') or 'group')
                key = str(payload.get('key') or '')
                gid = str(payload.get('group_id') or '')
                if not key or scope not in {'group', 'global'} or (scope == 'group' and (not gid)):
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'scope/key/group_id 无效'}})
                else:
                    try:
                        self.store.reset_template(scope, key, gid)
                        self.store.audit('INFO', 'web/templates', f'reset {scope} {key}')
                        return json_response({'ok': True, 'template': self.store.resolve_template(key, gid if scope == 'group' else '')})
                    except Exception as exc:
                        return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': str(exc)[:120]}})
    async def web_stats_overview(self):
        """中文说明：QGM2-统计概览"""
        if self.stats is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            return json_response({'ok': True, 'stats': self.stats.overview()})
    async def web_stats_group(self):
        """中文说明：QGM2-群统计"""
        if self.stats is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            gid = str(_query_arg('group_id') or '').strip()
            if not gid:
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
            else:
                return json_response({'ok': True, 'stats': self.stats.group_overview(gid)})
    async def web_stats_window(self):
        """中文说明：QGM2-时间窗口统计"""
        if self.stats is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        try:
            days = int(_query_arg('days') or 1)
        except Exception:
            days = 1
        return json_response({'ok': True, 'stats': self.stats.window_stats(days, str(_query_arg('group_id') or ''))})
    async def web_stats_daily(self):
        """中文说明：QGM2-按天统计"""
        if self.stats is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        try:
            days = int(_query_arg('days') or 7)
        except Exception:
            days = 7
        return json_response({'ok': True, 'stats': self.stats.daily_stats(days, str(_query_arg('group_id') or ''))})
    async def web_admins_list(self):
        """中文说明：QGM2-管理员提醒名单"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            gid = str(_query_arg('group_id') or '').strip()
            if not gid:
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id 必填'}})
            else:
                return json_response({'ok': True, 'admins': self.store.list_reminder_admins(gid), 'owner_openid': self.store.get_group_owner(gid)})
    async def web_admins_add(self):
        """中文说明：QGM2-添加管理员提醒"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                uid = str(payload.get('user_id') or '').strip()
                role = str(payload.get('role') or 'admin')[:30]
                if not gid or not uid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/user_id 必填'}})
                else:
                    self.store.add_admin(gid, uid, role)
                    self.store.audit('INFO', 'admins', f'add group={gid[:8]} user_tail={uid[(-6):]}')
                    return json_response({'ok': True, 'admins': self.store.list_reminder_admins(gid), 'owner_openid': self.store.get_group_owner(gid)})
    async def web_admins_remove(self):
        """中文说明：QGM2-移除管理员提醒"""
        if self.store is None:
            return json_response({'ok': False, 'error': {'code': 'SQLITE_UNAVAILABLE', 'message': '当前为维护模式'}})
        else:
            payload = await request.json(default={})
            if not isinstance(payload, dict):
                return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': '请求体必须是对象'}})
            else:
                gid = str(payload.get('group_id') or '').strip()
                uid = str(payload.get('user_id') or '').strip()
                if not gid or not uid:
                    return json_response({'ok': False, 'error': {'code': 'VALIDATION_FAILED', 'message': 'group_id/user_id 必填'}})
                else:
                    ok = self.store.remove_admin(gid, uid)
                    if ok:
                        self.store.audit('INFO', 'admins', f'remove group={gid[:8]} user_tail={uid[(-6):]}')
                    return json_response({'ok': True if ok else False, 'removed': ok})
