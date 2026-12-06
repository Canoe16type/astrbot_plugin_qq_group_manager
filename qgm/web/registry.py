"""Web API 注册表（63 个接口的路径/方法/处理函数）。"""

from __future__ import annotations

from functools import partial

from ..features.records import web as records_web
from ..features.status import web as status_web
from ..features.audit import web as audit_web
from ..kernel.constants import WEB_API_PREFIX


def _register_web_apis(host):
        ctx = host.context
        ctx.register_web_api(f"/{WEB_API_PREFIX}/status", host.web_status, ["GET"], "QQ群管-状态总览")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mutes", host.web_mutes, ["GET"], "QQ群管-禁言列表")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/records", partial(records_web.web_records, host), ["GET"], "QQ群管-插件处理记录")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/records/detail", partial(records_web.web_records_detail, host), ["GET"], "QQ群管-记录详情")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/records/clear", partial(records_web.web_records_clear, host), ["POST"], "QQ群管-清空插件记录")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/requests", host.web_requests, ["GET"], "QQ群管-待审批列表")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/logs", host.web_logs, ["GET"], "QQ群管-日志查询")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/logs/stream", host.web_logs_stream, ["GET"], "QQ群管-日志SSE")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/logs/clear", host.web_logs_clear, ["POST"], "QQ群管-清空日志")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/backups", partial(status_web.web_mod_backups, host), ["GET", "POST"], "数据-备份")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/data/migration", partial(status_web.web_mod_data_migration, host), ["GET"], "数据-迁移检查")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/onboarding", partial(status_web.web_mod_onboarding, host), ["GET"], "面板-新手检查")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/onboarding/dismiss", partial(status_web.web_mod_onboarding_dismiss, host), ["POST"], "面板-新手检查完成")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/guide", partial(status_web.web_mod_guide, host), ["GET"], "帮助-使用指南")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/poll", host.web_poll_now, ["POST"], "QQ群管-立即轮询")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/config", host.web_config_save, ["POST"], "QQ群管-保存默认禁言理由")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/config/schema", host.web_config_schema, ["GET"], "QQ群管-配置schema与当前值")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/config/save", host.web_config_bulk_save, ["POST"], "QQ群管-批量保存配置")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/templates/formats", host.web_tpl_formats, ["GET"], "QQ群管-消息模板格式")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/templates/formats/save", host.web_tpl_formats_save, ["POST"], "QQ群管-保存消息模板格式")
        # 群规审核（已并入管理面板 tab：pages/dashboard，路由前缀 mod/...）
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/groups", host.web_mod_groups, ["GET"], "审核-群列表")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/detail", host.web_mod_detail, ["GET"], "审核-单群详情(群规/设置/话术)")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/rules/templates", partial(audit_web.web_mod_rule_templates, host), ["GET"], "审核-群规模板")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/rules/save", host.web_mod_rules_save, ["POST"], "审核-保存群规")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/rules/transfer", host.web_mod_rules_transfer, ["POST"], "审核-转移群规到其他群")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/settings/save", host.web_mod_settings_save, ["POST"], "审核-保存举报设置")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/verdicts", host.web_mod_verdicts, ["GET"], "审核-判定记录")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/verdicts/export", host.web_mod_verdicts_export, ["GET"], "审核-导出判定记录")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/verdicts/delete", host.web_mod_verdicts_delete, ["POST"], "审核-删除单条判定记录")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/verdicts/clear", host.web_mod_verdicts_clear, ["POST"], "审核-清空判定记录")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/verdicts/revoke", host.web_mod_verdicts_revoke, ["POST"], "审核-撤销处罚")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/verdicts/prune", host.web_mod_verdicts_prune, ["POST"], "审核-按天清理判定记录")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/feedback", host.web_mod_feedback, ["POST"], "审核-误判标记")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/admins", host.web_mod_admins, ["GET"], "审核-提醒名单")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/admins/remove", host.web_mod_admins_remove, ["POST"], "审核-移出提醒名单")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/stats", host.web_mod_stats, ["GET"], "审核-统计")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/todo", host.web_mod_todo, ["GET"], "审核-待办队列")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/todo/handle", host.web_mod_todo_handle, ["POST"], "审核-处理待办")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/test", host.web_mod_test, ["POST"], "审核-试跑")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/group_rename", host.web_mod_group_rename, ["POST"], "审核-群备注名")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/mod/group_names/refresh", host.web_mod_group_names_refresh, ["POST"], "审核-拉取群名")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/members", host.web_members, ["GET"], "成员档案-列表")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/members/stats", host.web_members_stats, ["GET"], "成员档案-统计")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/members/rejoin", host.web_members_rejoin, ["GET"], "成员档案-多次文案开关")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/members/rejoin/save", host.web_members_rejoin_save, ["POST"], "成员档案-保存多次文案开关")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/members/update", host.web_members_update, ["POST"], "成员档案-改昵称/备注")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/members/delete", host.web_members_delete, ["POST"], "成员档案-删除")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/members/clear_left", host.web_members_clear_left, ["POST"], "成员档案-清理已退群")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/members/import", host.web_members_import, ["POST"], "成员档案-批量导入")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/members/sync", host.web_members_sync, ["POST"], "成员档案-官方接口同步")
        # 词库（公开词库 + 上传 + 白名单 + 命中测试）
        ctx.register_web_api(f"/{WEB_API_PREFIX}/lexicons", host.web_lexicons, ["GET"], "词库-列表与统计")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/lexicons/detail", host.web_lexicon_detail, ["GET"], "词库-详情与词条预览")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/lexicons/toggle", host.web_lexicon_toggle, ["POST"], "词库-启用/停用")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/lexicons/apply", host.web_lexicon_apply, ["POST"], "词库-批量启用")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/lexicons/upload", host.web_lexicon_upload, ["POST"], "词库-上传/粘贴")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/lexicons/fetch_upstream", host.web_lexicon_fetch_upstream, ["POST"], "词库-一键获取上游词库")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/lexicons/delete", host.web_lexicon_delete, ["POST"], "词库-删除")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/lexicons/rename", host.web_lexicon_rename, ["POST"], "词库-重命名")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/lexicons/export", host.web_lexicon_export, ["GET"], "词库-导出")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/lexicons/allow", host.web_lexicon_allow, ["POST"], "词库-白名单")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/lexicons/test", host.web_lexicon_test, ["POST"], "词库-命中测试")
        # 入群自动审批策略（QQ 官方 /v2/groups/join_approval_strategy）
        ctx.register_web_api(f"/{WEB_API_PREFIX}/approval/strategies", host.web_join_approval_list, ["GET"], "入群审批-策略列表")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/approval/save", host.web_join_approval_save, ["POST"], "入群审批-创建/修改策略")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/approval/toggle", host.web_join_approval_toggle, ["POST"], "入群审批-启停策略")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/approval/delete", host.web_join_approval_delete, ["POST"], "入群审批-删除策略")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/approval/execute", host.web_join_approval_execute, ["POST"], "入群审批-立即扫描")
        ctx.register_web_api(f"/{WEB_API_PREFIX}/approval/whitelist", host.web_join_approval_whitelist, ["POST"], "入群审批-白名单增删")
