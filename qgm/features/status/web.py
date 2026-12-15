"""日志与状态 Web API（SSE 心跳常量也在这里）。"""

from __future__ import annotations

import asyncio
import base64
import json
import traceback

from astrbot.api.web import json_response, request, stream_response

from ...kernel.constants import PLUGIN_NAME, PLUGIN_VERSION
from ...kernel import data_health, data_migration
from . import onboarding
from . import guide as guide_html
from ...kernel.timefmt import fmt_ts
from ...kernel.storage import DATA_LOCK
from pathlib import Path
from . import docs

LOG_SSE_HEARTBEAT_SEC = 15  # 日志 SSE 空闲保活间隔（秒）


async def web_logs(host):
        level = request.query.get("level", type=str) or "ALL"
        keyword = request.query.get("keyword", type=str) or ""
        limit = request.query.get("limit", getattr(host.log_buffer, "max_entries", 300), type=int)
        return json_response({"logs": host.log_buffer.search(level, keyword, limit),
                              **host.log_buffer.log_status()})

async def web_logs_stream(host):
        """SSE 日志流。

        没有新日志时必须定期发一行 SSE 注释（`: keepalive`）保活：
        否则连接会长时间零字节，被 Nginx / WebUI 反代按空闲超时断开，
        前端就表现为「断开几十秒」。注释行会被 EventSource 忽略，不影响数据。
        """
        async def gen():
            idx = host.log_buffer.last_index
            idle = 0
            try:
                while True:
                    entries = host.log_buffer.get_since(idx)
                    for e in entries:
                        yield f"data: {json.dumps(e, ensure_ascii=False)}\n\n"
                        idx = e["index"]
                    if entries:
                        idle = 0
                    else:
                        idle += 1
                        if idle >= LOG_SSE_HEARTBEAT_SEC:
                            idle = 0
                            yield ": keepalive\n\n"
                    await asyncio.sleep(1)
            except asyncio.CancelledError:
                # noqa: BLE001  # silent-cleanup —— 降级兜底，不影响主流程
                pass

        return stream_response(gen())

async def web_logs_clear(host):
        """清空内存日志，并删除磁盘上的日志文件（真正释放空间）。"""
        n = host.log_buffer.clear(remove_files=True)
        removed = int(getattr(host.log_buffer, "last_clear_removed", 0) or 0)
        host.logger.info(f"WebUI 清空日志：内存 {n} 条，磁盘删除 {removed} 个文件")
        return json_response({"cleared": n, "files_removed": removed, **host.log_buffer.log_status()})


async def web_status(host):
        # 面板上所有时间都按这个时区渲染（前端 chip / 脚注直接用这个值）
        timezone_name = host._refresh_timezone()
        groups = host._group_entries()
        return json_response({
            "plugin": PLUGIN_NAME,
            "version": PLUGIN_VERSION,
            "timezone": timezone_name,
            "platforms": host._platform_list(),
            "features": {
                "enable_mute": bool(host._read_config_value(("basic", "enable_mute"), default=True, legacy_keys=("enable_mute",))),
                "enable_approval": bool(host._read_config_value(("approval", "enable_approval"), default=True, legacy_keys=("enable_approval",))),
                "enable_join_request_notify": bool(host._read_config_value(("approval", "enable_join_request_notify"), default=True, legacy_keys=("enable_join_request_notify",))),
                "enable_welcome": bool(host._read_config_value(("basic", "enable_welcome"), default=True, legacy_keys=("enable_welcome",))),
                "enable_group_add_intro": bool(host._read_config_value(("basic", "enable_group_add_intro"), default=True, legacy_keys=("enable_group_add_intro",))),
                "enable_new_group_welcome": bool(host._read_config_value(("basic", "enable_new_group_welcome"), default=True, legacy_keys=("enable_new_group_welcome",))),
                "enable_review": bool(host._read_config_value(("moderation", "enable"), default=True, legacy_keys=("moderation_enable",))),
                "enable_recall": bool(host._read_config_value(("recall", "enable_recall"), default=True, legacy_keys=("enable_recall",))),
                "enable_member_remove_notify": bool(host._read_config_value(("member_event", "enable_member_remove_notify"), default=False, legacy_keys=("enable_member_remove_notify",))),
                "enable_member_registry": bool(host._read_config_value(("member_registry", "enabled"), default=True, legacy_keys=("member_registry_enabled",))),
            },
            "admin": {
                "mode": str(host._read_config_value(("admin", "admin_mode"), default="any", legacy_keys=("admin_mode",))),
                "use_astrbot_admin": bool(host._read_config_value(("admin", "admin_use_astrbot_admin"), default=True, legacy_keys=("admin_use_astrbot_admin",))),
                "use_qq_role": bool(host._read_config_value(("admin", "admin_use_qq_role"), default=True, legacy_keys=("admin_use_qq_role",))),
                "extra_openids": host._read_config_value(("admin", "admin_openids"), default=[], legacy_keys=("admin_openids",)) or [],
            },
            "target_groups": host._read_config_value(("basic", "target_group_openids"), default=[], legacy_keys=("target_group_openids",)) or [],
            "known_groups": groups,
            "pending_count": sum(len(v) for v in host._pending.values()),
            "poll_interval": int(host._read_config_value(("approval", "poll_interval"), default=30, legacy_keys=("poll_interval",)) or 30),
            "poll_running": bool(host._poll_task and not host._poll_task.done()),
            # 1.4.0：申请获取方式（事件为主 / 纯轮询 / 仅事件）与按钮通道状态
            "approval": {
                "join_event_mode": host._join_event_mode(),
                "poll_interval_effective": host._poll_interval_seconds(),
                "poll_interval_fallback": int(host._read_config_value(("approval", "poll_interval_fallback"), default=300, legacy_keys=("poll_interval_fallback",)) or 300),
                "buttons": {
                    "enabled": bool(host._join_button_options()[0]),
                    "channel_ready": host._button_channel_ready(),
                    "permission": host._join_button_options()[1],
                    "max_requests": host._join_button_options()[2],
                },
                "join_event": {
                    "total": host._join_event_total,
                    "last_at": host._join_event_last,
                    "last_text": fmt_ts(host._join_event_last) if host._join_event_last else "",
                    # 有群收到过事件 = 事件通道确实在推；一个都没收到多半是
                    # 机器人不是群管理员（平台不推），或者注入后还没重连完成
                    "groups_seen": len(host._join_event_at),
                },
                "interaction": {
                    "total": host._interaction_total,
                    "last_at": host._interaction_last,
                    "last_text": fmt_ts(host._interaction_last) if host._interaction_last else "",
                    "last_result": host._interaction_last_result,
                },
            },
            "log": {
                "level": str(host._read_config_value(("log", "log_level"), default="DEBUG", legacy_keys=("log_level",))),
                "entries": host.log_buffer.last_index + 1,
                "file": host.log_buffer.file_path,
            },
        })

async def web_requests(host):
        """GET /requests?group_openid=xxx 待处理入群申请。

        不传（或传 all）＝汇总全部已知群的申请（每条带所属群，便于分群查看）；
        传具体群＝只刷新并展示那一个群。_refresh_requests 内部失败会退回本地缓存。

        最外层再包一层兜底：面板这一块宁可显示「哪一步挂了」，也不要整块
        「加载失败: Internal server error」——500 一到前端就只剩一句通用报错，
        排查时完全看不出是哪一步炸的（历史现象：群选择器/群名元数据坏掉也会 500）。
        """
        try:
            return await host._web_requests_impl()
        except Exception as ex:  # noqa: BLE001

            tb = traceback.format_exc()
            host.logger.error(f"[/requests] 查询待审批列表失败: {ex}\n{tb}")
            return json_response({
                "error": "requests_failed",
                "message": str(ex) or ex.__class__.__name__,
                "scope": "all",
                "group_openid": "",
                "platform_id": "",
                "group_display": "",
                "groups": [],
                "selected": [],
                "requests": [],
                "errors": [{"group_openid": "", "group_display": "全部", "bot": "",
                            "error": str(ex) or ex.__class__.__name__}],
            })

async def web_poll_now(host):
        groups = host._managed_groups()
        results = {}
        for g, pid in groups.items():
            try:
                await host._poll_group(g, pid)
                results[g] = "ok"
            except Exception as e:
                results[g] = str(e)
        return json_response({"groups": results})






async def web_mod_backups(host):
        action = str(request.query.get("action") or "")
        payload = {}
        if not action:
            try:
                payload = await request.json(default={})
            except Exception:
                payload = {}
            action = str(payload.get("action") or "")
        if action == "export":
            try:
                name = str(request.query.get("name") or payload.get("name") or "")
                filename, raw = data_health.export_zip(host._plugin_data_dir(), name)
                host.logger.info(f"[数据][备份] 导出完成：{name} · {len(raw)} bytes")
                return json_response({"ok": True, "filename": filename, "data": base64.b64encode(raw).decode("ascii")})
            except Exception as e:
                host.logger.warning(f"[数据][备份] 导出失败：{name or '-'} · {e}")
                return json_response({"ok": False, "error": str(e)}, status_code=400)
        if not action:
            return json_response({"backups": data_health.backup_info(host._plugin_data_dir(), include_data=True)})
        try:
            if action == "create":
                cats = payload.get("categories") or list(data_health.CATEGORIES)
                files = []
                for c in cats:
                    files.extend(data_health.CATEGORIES.get(c, ()))
                data_health.backup(host._plugin_data_dir(), files=files, kind="manual", reason="manual",
                                   logger=host.logger)
                host.logger.info(f"[数据][备份] 创建完成 categories={cats} files={len(files)}")
                return json_response({"ok": True, "backups": data_health.backup_info(host._plugin_data_dir(), include_data=True)})
            if action == "restore":
                host.logger.info(f"[数据][恢复] 开始 name={payload.get('name') or '-'}")
                async with host._get_data_lock():
                    files = data_health.restore_backup(
                        host._plugin_data_dir(), str(payload.get("name") or ""), logger=host.logger)
                    host.logger.info(f"[数据][恢复] 文件已恢复，开始重载 files={len(files)}")
                    host._reload_after_restore()
                host.logger.info(f"[数据][备份] 恢复并重载完成：{payload.get('name')} · {len(files)} 个文件")
                return json_response({"ok": True, "restored": files, "reloaded": True})
            if action == "import":
                _b64 = str(payload.get("data") or "")
                if len(_b64) > (data_health.MAX_IMPORT_BYTES * 4 // 3) + 1024:
                    raise ValueError("备份文件过大")
                raw = base64.b64decode(_b64, validate=True)
                restored = data_health.import_zip(host._plugin_data_dir(), str(payload.get("name") or ""), raw)
                host.logger.info(f"[数据][备份] 导入完成：{payload.get('name')} · {len(restored)} 个文件")
                return json_response({"ok": True, "restored": restored})
            if action == "delete":
                name = str(payload.get("name") or "")
                data_health.delete_backup(host._plugin_data_dir(), name)
                host.logger.info(f"[数据][备份] 删除完成：{name}")
                return json_response({"ok": True})
            return json_response({"ok": False, "error": "未知操作"}, status_code=400)
        except Exception as e:
            host.logger.warning(f"[数据][备份] 操作失败：action={action} · {e}")
            return json_response({"ok": False, "error": str(e)}, status_code=400)


async def web_mod_data_migration(host):
        try:
            return json_response(data_migration.report(host._plugin_data_dir()))
        except Exception as e:
            host.logger.warning(f"[数据][迁移] 检查失败：{e}")
            return json_response({"status": "error", "issues": [str(e)]}, status_code=500)


async def web_mod_guide(host):
        try:
            return json_response({"html": guide_html.render_guide(str(request.query.get("theme") or "light"))})
        except Exception as e:
            host.logger.warning(f"[帮助] 渲染 GUIDE.md 失败：{e}")
            return json_response({"html": "", "error": str(e)}, status_code=500)


async def web_mod_onboarding(host):
    try:
        st = onboarding.state(host)
        return json_response({"items": await onboarding.checks(host), "dismissed": onboarding.is_dismissed(host), "completed": bool(st.get("completed"))})
    except Exception as e:
        host.logger.warning(f"[新手引导][检查] 执行失败：{e}")
        return json_response({"items": [], "error": str(e)}, status_code=500)


async def web_mod_onboarding_complete(host):
    items = await onboarding.checks(host)
    bad = [x for x in items if x.get("required") is not False and not x.get("ok")]
    if bad:
        return json_response({"ok": False, "error": "required checks incomplete", "items": bad}, status_code=409)
    onboarding.dismiss(host, completed=True)
    return json_response({"ok": True, "completed": True})


async def web_mod_onboarding_reset(host):
    onboarding.reset(host)
    return json_response({"ok": True, "dismissed": False})


async def web_mod_onboarding_dismiss(host):
        try:
            onboarding.dismiss(host)
            host.logger.info("[新手引导][完成] 全部检查通过，已关闭首页新手引导")
            return json_response({"ok": True})
        except Exception as e:
            host.logger.warning(f"[新手引导][检查] 保存状态失败：{e}")
            return json_response({"ok": False, "error": str(e)}, status_code=500)


def _about_state_path(host) -> Path:
    return Path(host._plugin_data_dir()) / "about_seen.json"


async def web_about(host):
    """关于弹窗状态 + 版本；首次打开自动显示。"""
    try:
        data = json.loads(_about_state_path(host).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001  # silent-cleanup（缺失按未看过）
        data = {}
    return json_response({"seen": bool(data.get("seen")), "version": PLUGIN_VERSION})


async def web_about_seen(host):
    try:
        p = _about_state_path(host)
        with DATA_LOCK:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps({"seen": True}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(p)
        return json_response({"ok": True, "seen": True})
    except Exception as e:  # noqa: BLE001  # silent-cleanup（写失败返回错误）
        return json_response({"ok": False, "error": str(e)[:160]}, status_code=500)


async def web_docs_nav(host):
    return json_response({"items": docs.nav()})


async def web_doc(host, key: str):
    data = docs.render_doc(key)
    if data is None:
        return json_response({"ok": False, "error": "document not found"}, status_code=404)
    return json_response(data)


async def web_mod_data_repair(host):
    try:
        import json as _json
        from pathlib import Path as _Path
        root = _Path(host._plugin_data_dir())
        repaired = data_health.repair_missing(root)
        _defaults = {
            "known_groups.json": {},
            "members.json": {"groups": {}},
            "member_stats.json": {"version": 1, "groups": {}},
            "member_daily_stats.json": {"version": 1, "groups": {}},
            "mute_history.json": {"seq": 0, "records": {}},
            "recall_history.json": {"seq": 0, "records": {}},
            "appeals.json": {"items": []},
            "group_intro_state.json": {"done": {}, "pending": {}},
            "variant_stats.json": {"version": 1, "groups": {}},
            "lexicon_state.json": {},
            "mod_settings.json": {}, "mod_templates.json": {}, "mod_rules.json": {},
            "mod_admins.json": {"groups": {}}, "mod_group_meta.json": {"groups": {}},
            "member_group_prefs.json": {}, "msg_formats.json": {},
        }
        with data_health.DATA_LOCK:
            for name in data_health.FILES:
                p = root / name
                if p.exists():
                    continue
                p.parent.mkdir(parents=True, exist_ok=True)
                if name.endswith(".jsonl"):
                    p.write_text("", encoding="utf-8")
                else:
                    p.write_text(_json.dumps(_defaults.get(name, {}), ensure_ascii=False, indent=2), encoding="utf-8")
                repaired.append(name)
        host.logger.info(f"[数据][修复] files={repaired}")
        return json_response({"ok": True, "repaired": repaired})
    except Exception as e:  # noqa: BLE001  # silent-cleanup
        host.logger.warning(f"[数据][修复] 失败：{e}")
        return json_response({"ok": False, "error": str(e)[:160]}, status_code=500)
