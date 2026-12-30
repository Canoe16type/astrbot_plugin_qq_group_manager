"""Minimal Web API routes for the 2.0 instance."""
from __future__ import annotations
from astrbot.api.web import request


def _wrap_api(host, fn, path):
    async def wrapped(*args, **kwargs):
        import json as _json
        import time as _t
        t0 = _t.perf_counter()
        method = str(getattr(request, "method", "-") or "-")
        grp = "-"; bot = "-"
        try:
            q = request.query
            gval = str(q.get("group_id") or "") if q is not None else ""
            if "::" in gval:
                bot, grp = gval.split("::", 1)
            elif gval:
                grp = gval
        except Exception:
            pass
        # 写接口兜底审计：处理器本身没写审计时，由路由层补一条中文操作日志，保证没有漏记
        write_method = method.upper() in ("POST", "PUT", "PATCH", "DELETE")
        before_audit = -1
        if write_method:
            try:
                if getattr(host, "store", None) is not None:
                    before_audit = int(host.store.count_audit("", "", "", ""))
            except Exception:
                before_audit = -1
        try:
            res = await fn(*args, **kwargs)
            ms = int((_t.perf_counter() - t0) * 1000)
            body = bytes(getattr(res, "body", b"") or b"")
            ok_flag = True; err_code = ""; err_msg = ""
            try:
                data = _json.loads(body.decode("utf-8", errors="ignore"))
                if isinstance(data, dict):
                    ok_flag = bool(data.get("ok", True))
                    err = data.get("error")
                    if isinstance(err, dict):
                        err_code = str(err.get("code") or "")
                        err_msg = str(err.get("message") or "")
            except Exception:
                pass
            if ok_flag:
                host._log("DEBUG", "api", f"ms={ms} method={method} path={path}", bot=bot, group=grp, op=path,
                          result="ok", actor="网页管理员", content=f"调用接口 {method} {path}，耗时 {ms} 毫秒")
            else:
                host._log("WARN", "api", f"ms={ms} code={err_code or '-'} message={err_msg[:200]}",
                          bot=bot, group=grp, op=path, result="failed", actor="网页管理员",
                          content=f"接口 {method} {path} 调用失败：{err_msg or err_code or '未知错误'}")
            if write_method:
                try:
                    if getattr(host, "store", None) is not None:
                        after_audit = int(host.store.count_audit("", "", "", ""))
                        # 处理器没有自己记审计时补一条通用操作审计；失败必须有审计
                        if (not ok_flag) or (before_audit >= 0 and after_audit == before_audit):
                            host.store.audit("INFO" if ok_flag else "ERROR", "web_api", f"{method} {path}",
                                             actor="网页管理员", bot=bot, group=grp,
                                             action="网页操作" if ok_flag else "网页操作失败",
                                             content=f"调用接口 {path}：" + ("操作成功" if ok_flag else (err_msg or err_code or "操作失败")),
                                             result="成功" if ok_flag else "失败")
                except Exception:
                    pass
            return res
        except Exception as exc:
            ms = int((_t.perf_counter() - t0) * 1000)
            host._log("ERROR", "api", f"ms={ms} error={type(exc).__name__}: {str(exc)[:200]}",
                      bot=bot, group=grp, op=path, result="error", actor="网页管理员",
                      content=f"接口 {method} {path} 发生异常：{type(exc).__name__}: {str(exc)[:200]}")
            if write_method:
                try:
                    if getattr(host, "store", None) is not None:
                        host.store.audit("ERROR", "web_api", f"{method} {path}", actor="网页管理员", bot=bot, group=grp,
                                         action="网页操作失败", content=f"调用接口 {path} 异常：{type(exc).__name__}: {str(exc)[:160]}", result="失败")
                except Exception:
                    pass
            raise
    return wrapped


def register_routes(host, plugin_name: str) -> None:
    ctx = host.context
    p = f"/{plugin_name}"
    ctx.register_web_api(f"{p}/docs/list", _wrap_api(host, host.web_docs_list_get, f"{p}/docs/list"), ["GET"], "文档中心：全部文档列表（不含 README/CHANGELOG）")
    ctx.register_web_api(f"{p}/guide", _wrap_api(host, host.web_guide_get, f"{p}/guide"), ["GET"], "完全指南 Markdown")
    ctx.register_web_api(f"{p}/migration/v1_status", _wrap_api(host, host.web_migration_v1_status, f"{p}/migration/v1_status"), ["GET"], "1.x 旧数据迁移状态")
    ctx.register_web_api(f"{p}/migration/v1_upload", _wrap_api(host, host.web_migration_v1_upload, f"{p}/migration/v1_upload"), ["POST"], "上传旧版 1.x 备份/数据文件并自动映射迁移")
    ctx.register_web_api(f"{p}/data_files", _wrap_api(host, host.web_data_files_get, f"{p}/data_files"), ["GET"], "数据文件清单（路径/大小/分类）")
    ctx.register_web_api(f"{p}/data_file/delete", _wrap_api(host, host.web_data_file_delete, f"{p}/data_file/delete"), ["POST"], "删除单个数据文件")
    ctx.register_web_api(f"{p}/data_files/clear", _wrap_api(host, host.web_data_files_clear, f"{p}/data_files/clear"), ["POST"], "清空全部数据文件")
    ctx.register_web_api(f"{p}/status", _wrap_api(host, host.web_status, f"{p}/status"), ["GET"], "QGM2-状态")
    ctx.register_web_api(f"{p}/selfcheck", _wrap_api(host, host.web_selfcheck, f"{p}/selfcheck"), ["GET"], "QGM2-自检")
    ctx.register_web_api(f"{p}/settings", _wrap_api(host, host.web_settings_get, f"{p}/settings"), ["GET"], "QGM2-读取设置")
    ctx.register_web_api(f"{p}/settings", _wrap_api(host, host.web_settings_set, f"{p}/settings"), ["POST"], "QGM2-保存设置")
    ctx.register_web_api(f"{p}/templates", _wrap_api(host, host.web_templates_get, f"{p}/templates"), ["GET"], "QGM2-模板列表")
    ctx.register_web_api(f"{p}/templates", _wrap_api(host, host.web_templates_set, f"{p}/templates"), ["POST"], "QGM2-保存模板")
    ctx.register_web_api(f"{p}/templates/preview", _wrap_api(host, host.web_templates_preview, f"{p}/templates/preview"), ["POST"], "QGM2-模板预览")
    ctx.register_web_api(f"{p}/templates/reset", _wrap_api(host, host.web_templates_reset, f"{p}/templates/reset"), ["POST"], "QGM2-恢复默认模板")
    ctx.register_web_api(f"{p}/group/rename", _wrap_api(host, host.web_group_rename, f"{p}/group/rename"), ["POST"], "QGM2-群备注")
    ctx.register_web_api(f"{p}/group/info", _wrap_api(host, host.web_group_info, f"{p}/group/info"), ["GET"], "QGM2-群信息")
    ctx.register_web_api(f"{p}/group/bot_state", _wrap_api(host, host.web_group_bot_state, f"{p}/group/bot_state"), ["GET"], "QGM2-机器人状态")
    ctx.register_web_api(f"{p}/bot/info", _wrap_api(host, host.web_bot_info, f"{p}/bot/info"), ["GET"], "QGM2-机器人信息")
    ctx.register_web_api(f"{p}/members/sync", _wrap_api(host, host.web_members_sync, f"{p}/members/sync"), ["POST"], "QGM2-同步官方成员")
    ctx.register_web_api(f"{p}/member/refresh", _wrap_api(host, host.web_member_refresh, f"{p}/member/refresh"), ["POST"], "QGM2-刷新成员资料")
    ctx.register_web_api(f"{p}/group/context", _wrap_api(host, host.web_group_context, f"{p}/group/context"), ["GET"], "QGM2-群上下文")
    ctx.register_web_api(f"{p}/audit_log", _wrap_api(host, host.web_audit_log, f"{p}/audit_log"), ["GET"], "QGM2-审计日志")
    ctx.register_web_api(f"{p}/stats/overview", _wrap_api(host, host.web_stats_overview, f"{p}/stats/overview"), ["GET"], "QGM2-统计概览")
    ctx.register_web_api(f"{p}/stats/group", _wrap_api(host, host.web_stats_group, f"{p}/stats/group"), ["GET"], "QGM2-群统计")
    ctx.register_web_api(f"{p}/stats/window", _wrap_api(host, host.web_stats_window, f"{p}/stats/window"), ["GET"], "QGM2-时间窗口统计")
    ctx.register_web_api(f"{p}/stats/daily", _wrap_api(host, host.web_stats_daily, f"{p}/stats/daily"), ["GET"], "QGM2-按天统计")
    ctx.register_web_api(f"{p}/admins", _wrap_api(host, host.web_admins_list, f"{p}/admins"), ["GET"], "QGM2-管理员提醒名单")
    ctx.register_web_api(f"{p}/admins/add", _wrap_api(host, host.web_admins_add, f"{p}/admins/add"), ["POST"], "QGM2-添加管理员提醒")
    ctx.register_web_api(f"{p}/admins/remove", _wrap_api(host, host.web_admins_remove, f"{p}/admins/remove"), ["POST"], "QGM2-移除管理员提醒")
    ctx.register_web_api(f"{p}/members/rejoin", _wrap_api(host, host.web_members_rejoin_get, f"{p}/members/rejoin"), ["GET"], "QGM2-多次退群文案")
    ctx.register_web_api(f"{p}/members/clear_left", _wrap_api(host, host.web_members_clear_left, f"{p}/members/clear_left"), ["POST"], "QGM2-清理已退群成员")
    ctx.register_web_api(f"{p}/members/mark_left", _wrap_api(host, host.web_members_mark_left, f"{p}/members/mark_left"), ["POST"], "QGM2-标记成员退群")
    ctx.register_web_api(f"{p}/group/settings/reset", _wrap_api(host, host.web_group_settings_reset, f"{p}/group/settings/reset"), ["POST"], "QGM2-重置群设置继承")
    ctx.register_web_api(f"{p}/members/rejoin", _wrap_api(host, host.web_members_rejoin_set, f"{p}/members/rejoin"), ["POST"], "QGM2-保存多次退群文案")
    ctx.register_web_api(f"{p}/groups", _wrap_api(host, host.web_groups_get, f"{p}/groups"), ["GET"], "QGM2-群列表")
    ctx.register_web_api(f"{p}/group/settings", _wrap_api(host, host.web_group_settings_get, f"{p}/group/settings"), ["GET"], "QGM2-群设置读取")
    ctx.register_web_api(f"{p}/group/settings", _wrap_api(host, host.web_group_settings_set, f"{p}/group/settings"), ["POST"], "QGM2-群设置保存")
    ctx.register_web_api(f"{p}/moderation/test", _wrap_api(host, host.web_moderation_test, f"{p}/moderation/test"), ["POST"], "QGM2-审核测试")
    ctx.register_web_api(f"{p}/verdicts", _wrap_api(host, host.web_verdicts_get, f"{p}/verdicts"), ["GET"], "QGM2-审核记录")
    ctx.register_web_api(f"{p}/approval/requests", _wrap_api(host, host.web_approval_requests, f"{p}/approval/requests"), ["GET"], "QGM2-入群申请")
    ctx.register_web_api(f"{p}/approval/action", _wrap_api(host, host.web_approval_action, f"{p}/approval/action"), ["POST"], "QGM2-入群审批")
    ctx.register_web_api(f"{p}/backup/create", _wrap_api(host, host.web_backup_create, f"{p}/backup/create"), ["POST"], "QGM2-创建备份")
    ctx.register_web_api(f"{p}/backup/list", _wrap_api(host, host.web_backup_list, f"{p}/backup/list"), ["GET"], "QGM2-备份列表")
    ctx.register_web_api(f"{p}/backup/restore", _wrap_api(host, host.web_backup_restore, f"{p}/backup/restore"), ["POST"], "QGM2-恢复备份")
    ctx.register_web_api(f"{p}/auto-approval/list", _wrap_api(host, host.web_auto_approval_list, f"{p}/auto-approval/list"), ["GET"], "QGM2-自动审批策略")
    ctx.register_web_api(f"{p}/auto-approval/create", _wrap_api(host, host.web_auto_approval_create, f"{p}/auto-approval/create"), ["POST"], "QGM2-创建自动审批策略")
    ctx.register_web_api(f"{p}/auto-approval/update", _wrap_api(host, host.web_auto_approval_update, f"{p}/auto-approval/update"), ["POST"], "QGM2-修改自动审批策略")
    ctx.register_web_api(f"{p}/auto-approval/delete", _wrap_api(host, host.web_auto_approval_delete, f"{p}/auto-approval/delete"), ["POST"], "QGM2-删除自动审批策略")
    ctx.register_web_api(f"{p}/auto-approval/execute", _wrap_api(host, host.web_auto_approval_execute, f"{p}/auto-approval/execute"), ["POST"], "QGM2-执行自动审批策略")
    ctx.register_web_api(f"{p}/auto-approval/whitelist", _wrap_api(host, host.web_auto_approval_whitelist, f"{p}/auto-approval/whitelist"), ["POST"], "QGM2-更新自动审批白名单")
    ctx.register_web_api(f"{p}/members", _wrap_api(host, host.web_members_get, f"{p}/members"), ["GET"], "QGM2-成员列表")
    ctx.register_web_api(f"{p}/members/update", _wrap_api(host, host.web_members_update, f"{p}/members/update"), ["POST"], "QGM2-成员更新")
    ctx.register_web_api(f"{p}/lexicons", _wrap_api(host, host.web_lexicons_get, f"{p}/lexicons"), ["GET"], "QGM2-词库列表")
    ctx.register_web_api(f"{p}/lexicons", _wrap_api(host, host.web_lexicons_set, f"{p}/lexicons"), ["POST"], "QGM2-保存词库")
    ctx.register_web_api(f"{p}/lexicons/delete", _wrap_api(host, host.web_lexicons_delete, f"{p}/lexicons/delete"), ["POST"], "QGM2-删除词库")
    ctx.register_web_api(f"{p}/lexicons/upstream", _wrap_api(host, host.web_lexicons_upstream, f"{p}/lexicons/upstream"), ["POST"], "QGM2-从上游获取词库")
    ctx.register_web_api(f"{p}/rules", _wrap_api(host, host.web_rules_get, f"{p}/rules"), ["GET"], "QGM2-群规列表")
    ctx.register_web_api(f"{p}/rules", _wrap_api(host, host.web_rules_add, f"{p}/rules"), ["POST"], "QGM2-添加群规")
    ctx.register_web_api(f"{p}/rules/update", _wrap_api(host, host.web_rules_update, f"{p}/rules/update"), ["POST"], "QGM2-更新群规")
    ctx.register_web_api(f"{p}/rules/delete", _wrap_api(host, host.web_rules_delete, f"{p}/rules/delete"), ["POST"], "QGM2-删除群规")
    ctx.register_web_api(f"{p}/rules/clear", _wrap_api(host, host.web_rules_clear, f"{p}/rules/clear"), ["POST"], "QGM2-清空群规")
    ctx.register_web_api(f"{p}/penalties/revoke", _wrap_api(host, host.web_penalties_revoke, f"{p}/penalties/revoke"), ["POST"], "QGM2-撤销禁言处罚")
    ctx.register_web_api(f"{p}/logs", _wrap_api(host, host.web_logs_get, f"{p}/logs"), ["GET"], "QGM2-插件日志")
    ctx.register_web_api(f"{p}/logs/stream", host.web_logs_stream, ["GET"], "QGM2-日志SSE")
    ctx.register_web_api(f"{p}/audit_log/stream", _wrap_api(host, host.web_audit_log_stream, f"{p}/audit_log/stream"), ["GET"], "审计日志 SSE 实时流")
    ctx.register_web_api(f"{p}/logs/clear", _wrap_api(host, host.web_logs_clear, f"{p}/logs/clear"), ["POST"], "QGM2-清理日志")
    ctx.register_web_api(f"{p}/logs/files", _wrap_api(host, host.web_logs_files, f"{p}/logs/files"), ["GET"], "QGM2-每日日志文件")
    ctx.register_web_api(f"{p}/logs/file", _wrap_api(host, host.web_logs_file_read, f"{p}/logs/file"), ["GET"], "QGM2-读取每日日志")
    ctx.register_web_api(f"{p}/logs/files/delete", _wrap_api(host, host.web_logs_file_delete, f"{p}/logs/files/delete"), ["POST"], "QGM2-删除日志文件")
    ctx.register_web_api(f"{p}/diagnostics", _wrap_api(host, host.web_diagnostics, f"{p}/diagnostics"), ["GET"], "QGM2-运行诊断")
    ctx.register_web_api(f"{p}/evidence/stats", _wrap_api(host, host.web_evidence_stats, f"{p}/evidence/stats"), ["GET"], "QGM2-图片证据统计")
    ctx.register_web_api(f"{p}/evidence/cleanup", _wrap_api(host, host.web_evidence_cleanup, f"{p}/evidence/cleanup"), ["POST"], "QGM2-图片证据清理")
    ctx.register_web_api(f"{p}/evidence/save", _wrap_api(host, host.web_evidence_save, f"{p}/evidence/save"), ["POST"], "QGM2-保存图片证据")
    ctx.register_web_api(f"{p}/evidence/list", _wrap_api(host, host.web_evidence_list, f"{p}/evidence/list"), ["GET"], "QGM2-图片证据列表")
    ctx.register_web_api(f"{p}/appeals", _wrap_api(host, host.web_appeals_get, f"{p}/appeals"), ["GET"], "QGM2-申诉列表")
    ctx.register_web_api(f"{p}/appeals/create", _wrap_api(host, host.web_appeals_create, f"{p}/appeals/create"), ["POST"], "QGM2-创建申诉")
    ctx.register_web_api(f"{p}/appeals/resolve", _wrap_api(host, host.web_appeals_resolve, f"{p}/appeals/resolve"), ["POST"], "QGM2-处理申诉")
    ctx.register_web_api(f"{p}/penalties", _wrap_api(host, host.web_penalties_get, f"{p}/penalties"), ["GET"], "QGM2-处罚记录")
    ctx.register_web_api(f"{p}/verdicts/detail", _wrap_api(host, host.web_verdict_detail, f"{p}/verdicts/detail"), ["GET"], "QGM2-判定详情")
    ctx.register_web_api(f"{p}/verdicts/clear", _wrap_api(host, host.web_verdicts_clear, f"{p}/verdicts/clear"), ["POST"], "QGM2-清空判定记录")
    ctx.register_web_api(f"{p}/verdicts/export", _wrap_api(host, host.web_verdicts_export, f"{p}/verdicts/export"), ["GET"], "QGM2-导出判定记录")
    ctx.register_web_api(f"{p}/rules/transfer", _wrap_api(host, host.web_rules_transfer, f"{p}/rules/transfer"), ["POST"], "QGM2-复制群规到其他群")
    ctx.register_web_api(f"{p}/lexicons/toggle", _wrap_api(host, host.web_lexicons_toggle, f"{p}/lexicons/toggle"), ["POST"], "QGM2-启用/停用词库")
    ctx.register_web_api(f"{p}/lexicons/rename", _wrap_api(host, host.web_lexicons_rename, f"{p}/lexicons/rename"), ["POST"], "QGM2-重命名词库")
    ctx.register_web_api(f"{p}/lexicons/export", _wrap_api(host, host.web_lexicons_export, f"{p}/lexicons/export"), ["GET"], "QGM2-导出词库")
    ctx.register_web_api(f"{p}/lexicons/test", _wrap_api(host, host.web_lexicons_test, f"{p}/lexicons/test"), ["POST"], "QGM2-词库命中测试")
    ctx.register_web_api(f"{p}/members/delete", _wrap_api(host, host.web_members_delete, f"{p}/members/delete"), ["POST"], "QGM2-删除成员档案")
    ctx.register_web_api(f"{p}/members/import", _wrap_api(host, host.web_members_import, f"{p}/members/import"), ["POST"], "QGM2-批量导入成员")
    ctx.register_web_api(f"{p}/group/purge", _wrap_api(host, host.web_group_purge, f"{p}/group/purge"), ["POST"], "QGM2-清理整群数据")
    ctx.register_web_api(f"{p}/group/refresh_name", _wrap_api(host, host.web_group_refresh_name, f"{p}/group/refresh_name"), ["POST"], "QGM2-刷新群名")
    ctx.register_web_api(f"{p}/verdicts/prune", _wrap_api(host, host.web_verdicts_prune, f"{p}/verdicts/prune"), ["POST"], "QGM2-裁剪判定记录")
    ctx.register_web_api(f"{p}/maintenance/repair", _wrap_api(host, host.web_data_repair, f"{p}/maintenance/repair"), ["POST"], "QGM2-数据修复")
    ctx.register_web_api(f"{p}/auto-approval/toggle", _wrap_api(host, host.web_auto_approval_toggle, f"{p}/auto-approval/toggle"), ["POST"], "QGM2-启停自动审批策略")
    ctx.register_web_api(f"{p}/onboarding", _wrap_api(host, host.web_onboarding_get, f"{p}/onboarding"), ["GET"], "QGM2-读取引导状态")
    ctx.register_web_api(f"{p}/onboarding", _wrap_api(host, host.web_onboarding_set, f"{p}/onboarding"), ["POST"], "QGM2-更新引导状态")
    ctx.register_web_api(f"{p}/config/schema", _wrap_api(host, host.web_config_schema_get, f"{p}/config/schema"), ["GET"], "QGM2-配置schema")
    ctx.register_web_api(f"{p}/about", _wrap_api(host, host.web_about_get, f"{p}/about"), ["GET"], "QGM2-关于")
    ctx.register_web_api(f"{p}/templates/preview_image", _wrap_api(host, host.web_templates_preview_image, f"{p}/templates/preview_image"), ["POST"], "QGM2-图片模板预览")
    ctx.register_web_api(f"{p}/approval/save", _wrap_api(host, host.web_approval_save, f"{p}/approval/save"), ["POST"], "QGM2-新建或修改自动审批策略")
    ctx.register_web_api(f"{p}/approval/whitelist", _wrap_api(host, host.web_approval_whitelist, f"{p}/approval/whitelist"), ["POST"], "QGM2-增删自动审批白名单")
    ctx.register_web_api(f"{p}/backup/delete", _wrap_api(host, host.web_backup_delete, f"{p}/backup/delete"), ["POST"], "QGM2-删除备份")
    ctx.register_web_api(f"{p}/backup/import", _wrap_api(host, host.web_backup_import, f"{p}/backup/import"), ["POST"], "QGM2-导入备份文件")
    ctx.register_web_api(f"{p}/backup/export", _wrap_api(host, host.web_backup_export, f"{p}/backup/export"), ["GET"], "QGM2-导出下载备份")
    ctx.register_web_api(f"{p}/rules/templates", _wrap_api(host, host.web_rules_templates, f"{p}/rules/templates"), ["GET"], "QGM2-群规模板列表")
    ctx.register_web_api(f"{p}/rules/apply_template", _wrap_api(host, host.web_rules_apply_template, f"{p}/rules/apply_template"), ["POST"], "QGM2-套用群规模板")
    ctx.register_web_api(f"{p}/lexicons/import", _wrap_api(host, host.web_lexicons_import, f"{p}/lexicons/import"), ["POST"], "QGM2-导入1.20词库JSON")
    ctx.register_web_api(f"{p}/lexicons/export_all", _wrap_api(host, host.web_lexicons_export_all, f"{p}/lexicons/export_all"), ["GET"], "QGM2-导出全部词库JSON")
    ctx.register_web_api(f"{p}/audit_log/delete", _wrap_api(host, host.web_audit_log_delete, f"{p}/audit_log/delete"), ["POST"], "QGM2-删除单条审计记录")
    ctx.register_web_api(f"{p}/audit_log/clear", _wrap_api(host, host.web_audit_log_clear, f"{p}/audit_log/clear"), ["POST"], "QGM2-按筛选或全部清理审计日志")
    ctx.register_web_api(f"{p}/todo/list", _wrap_api(host, host.web_todo_list, f"{p}/todo/list"), ["GET"], "QGM2-待办队列列表")
    ctx.register_web_api(f"{p}/todo/resolve", _wrap_api(host, host.web_todo_resolve, f"{p}/todo/resolve"), ["POST"], "QGM2-处理待办项")
    ctx.register_web_api(f"{p}/providers", _wrap_api(host, host.web_providers_get, f"{p}/providers"), ["GET"], "QGM2-AstrBot已配置模型列表")
    ctx.register_web_api(f"{p}/stats/model", _wrap_api(host, host.web_stats_model, f"{p}/stats/model"), ["GET"], "QGM2-模型与缓存统计")
    ctx.register_web_api(f"{p}/ui_state", _wrap_api(host, host.web_ui_state_get, f"{p}/ui_state"), ["GET"], "QGM2-读取界面UI状态")
    ctx.register_web_api(f"{p}/ui_state/set", _wrap_api(host, host.web_ui_state_set, f"{p}/ui_state/set"), ["POST"], "QGM2-保存界面UI状态")
