# Web API Contract (Backend -> Frontend)

生成的接口清单；前端重写时以本文件 + `qgm2/adapters/web/routes.py` 为准。

- 接口数量：114
- 插件前缀：`/astrbot_plugin_qq_group_manager`

| Method | Path | Handler | Description |
|---|---|---|---|
| GET | `/guide` | `web_guide_get` | 完全指南 Markdown |
| GET | `/migration/v1_status` | `web_migration_v1_status` | 1.x 旧数据迁移状态 |
| POST | `/migration/v1_upload` | `web_migration_v1_upload` | 上传旧版 1.x 备份/数据文件并自动映射迁移 |
| GET | `/data_files` | `web_data_files_get` | 数据文件清单（路径/大小/分类） |
| POST | `/data_file/delete` | `web_data_file_delete` | 删除单个数据文件 |
| POST | `/data_files/clear` | `web_data_files_clear` | 清空全部数据文件 |
| GET | `/status` | `web_status` | QGM2-状态 |
| GET | `/selfcheck` | `web_selfcheck` | QGM2-自检 |
| GET | `/settings` | `web_settings_get` | QGM2-读取设置 |
| POST | `/settings` | `web_settings_set` | QGM2-保存设置 |
| GET | `/templates` | `web_templates_get` | QGM2-模板列表 |
| POST | `/templates` | `web_templates_set` | QGM2-保存模板 |
| POST | `/templates/preview` | `web_templates_preview` | QGM2-模板预览 |
| POST | `/templates/reset` | `web_templates_reset` | QGM2-恢复默认模板 |
| POST | `/group/rename` | `web_group_rename` | QGM2-群备注 |
| GET | `/group/info` | `web_group_info` | QGM2-群信息 |
| GET | `/group/bot_state` | `web_group_bot_state` | QGM2-机器人状态 |
| GET | `/bot/info` | `web_bot_info` | QGM2-机器人信息 |
| POST | `/members/sync` | `web_members_sync` | QGM2-同步官方成员 |
| POST | `/member/refresh` | `web_member_refresh` | QGM2-刷新成员资料 |
| GET | `/group/context` | `web_group_context` | QGM2-群上下文 |
| GET | `/audit_log` | `web_audit_log` | QGM2-审计日志 |
| GET | `/stats/overview` | `web_stats_overview` | QGM2-统计概览 |
| GET | `/stats/group` | `web_stats_group` | QGM2-群统计 |
| GET | `/stats/window` | `web_stats_window` | QGM2-时间窗口统计 |
| GET | `/stats/daily` | `web_stats_daily` | QGM2-按天统计 |
| GET | `/admins` | `web_admins_list` | QGM2-管理员提醒名单 |
| POST | `/admins/add` | `web_admins_add` | QGM2-添加管理员提醒 |
| POST | `/admins/remove` | `web_admins_remove` | QGM2-移除管理员提醒 |
| GET | `/members/rejoin` | `web_members_rejoin_get` | QGM2-多次退群文案 |
| POST | `/members/clear_left` | `web_members_clear_left` | QGM2-清理已退群成员 |
| POST | `/members/mark_left` | `web_members_mark_left` | QGM2-标记成员退群 |
| POST | `/group/settings/reset` | `web_group_settings_reset` | QGM2-重置群设置继承 |
| POST | `/members/rejoin` | `web_members_rejoin_set` | QGM2-保存多次退群文案 |
| GET | `/groups` | `web_groups_get` | QGM2-群列表 |
| GET | `/group/settings` | `web_group_settings_get` | QGM2-群设置读取 |
| POST | `/group/settings` | `web_group_settings_set` | QGM2-群设置保存 |
| POST | `/moderation/test` | `web_moderation_test` | QGM2-审核测试 |
| GET | `/verdicts` | `web_verdicts_get` | QGM2-审核记录 |
| GET | `/approval/requests` | `web_approval_requests` | QGM2-入群申请 |
| POST | `/approval/action` | `web_approval_action` | QGM2-入群审批 |
| POST | `/backup/create` | `web_backup_create` | QGM2-创建备份 |
| GET | `/backup/list` | `web_backup_list` | QGM2-备份列表 |
| POST | `/backup/restore` | `web_backup_restore` | QGM2-恢复备份 |
| GET | `/auto-approval/list` | `web_auto_approval_list` | QGM2-自动审批策略 |
| POST | `/auto-approval/create` | `web_auto_approval_create` | QGM2-创建自动审批策略 |
| POST | `/auto-approval/update` | `web_auto_approval_update` | QGM2-修改自动审批策略 |
| POST | `/auto-approval/delete` | `web_auto_approval_delete` | QGM2-删除自动审批策略 |
| POST | `/auto-approval/execute` | `web_auto_approval_execute` | QGM2-执行自动审批策略 |
| POST | `/auto-approval/whitelist` | `web_auto_approval_whitelist` | QGM2-更新自动审批白名单 |
| GET | `/members` | `web_members_get` | QGM2-成员列表 |
| POST | `/members/update` | `web_members_update` | QGM2-成员更新 |
| GET | `/lexicons` | `web_lexicons_get` | QGM2-词库列表 |
| POST | `/lexicons` | `web_lexicons_set` | QGM2-保存词库 |
| POST | `/lexicons/delete` | `web_lexicons_delete` | QGM2-删除词库 |
| POST | `/lexicons/upstream` | `web_lexicons_upstream` | QGM2-从上游获取词库 |
| GET | `/rules` | `web_rules_get` | QGM2-群规列表 |
| POST | `/rules` | `web_rules_add` | QGM2-添加群规 |
| POST | `/rules/update` | `web_rules_update` | QGM2-更新群规 |
| POST | `/rules/delete` | `web_rules_delete` | QGM2-删除群规 |
| POST | `/rules/clear` | `web_rules_clear` | QGM2-清空群规 |
| POST | `/penalties/revoke` | `web_penalties_revoke` | QGM2-撤销禁言处罚 |
| GET | `/logs` | `web_logs_get` | QGM2-插件日志 |
| GET | `/audit_log/stream` | `web_audit_log_stream` | 审计日志 SSE 实时流 |
| POST | `/logs/clear` | `web_logs_clear` | QGM2-清理日志 |
| GET | `/logs/files` | `web_logs_files` | QGM2-每日日志文件 |
| GET | `/logs/file` | `web_logs_file_read` | QGM2-读取每日日志 |
| POST | `/logs/files/delete` | `web_logs_file_delete` | QGM2-删除日志文件 |
| GET | `/diagnostics` | `web_diagnostics` | QGM2-运行诊断 |
| GET | `/evidence/stats` | `web_evidence_stats` | QGM2-图片证据统计 |
| POST | `/evidence/cleanup` | `web_evidence_cleanup` | QGM2-图片证据清理 |
| POST | `/evidence/save` | `web_evidence_save` | QGM2-保存图片证据 |
| GET | `/evidence/list` | `web_evidence_list` | QGM2-图片证据列表 |
| GET | `/appeals` | `web_appeals_get` | QGM2-申诉列表 |
| POST | `/appeals/create` | `web_appeals_create` | QGM2-创建申诉 |
| POST | `/appeals/resolve` | `web_appeals_resolve` | QGM2-处理申诉 |
| GET | `/penalties` | `web_penalties_get` | QGM2-处罚记录 |
| GET | `/verdicts/detail` | `web_verdict_detail` | QGM2-判定详情 |
| POST | `/verdicts/clear` | `web_verdicts_clear` | QGM2-清空判定记录 |
| GET | `/verdicts/export` | `web_verdicts_export` | QGM2-导出判定记录 |
| POST | `/rules/transfer` | `web_rules_transfer` | QGM2-复制群规到其他群 |
| POST | `/lexicons/toggle` | `web_lexicons_toggle` | QGM2-启用/停用词库 |
| POST | `/lexicons/rename` | `web_lexicons_rename` | QGM2-重命名词库 |
| GET | `/lexicons/export` | `web_lexicons_export` | QGM2-导出词库 |
| POST | `/lexicons/test` | `web_lexicons_test` | QGM2-词库命中测试 |
| POST | `/members/delete` | `web_members_delete` | QGM2-删除成员档案 |
| POST | `/members/import` | `web_members_import` | QGM2-批量导入成员 |
| POST | `/group/purge` | `web_group_purge` | QGM2-清理整群数据 |
| POST | `/group/refresh_name` | `web_group_refresh_name` | QGM2-刷新群名 |
| POST | `/verdicts/prune` | `web_verdicts_prune` | QGM2-裁剪判定记录 |
| POST | `/maintenance/repair` | `web_data_repair` | QGM2-数据修复 |
| POST | `/auto-approval/toggle` | `web_auto_approval_toggle` | QGM2-启停自动审批策略 |
| GET | `/onboarding` | `web_onboarding_get` | QGM2-读取引导状态 |
| POST | `/onboarding` | `web_onboarding_set` | QGM2-更新引导状态 |
| GET | `/config/schema` | `web_config_schema_get` | QGM2-配置schema |
| GET | `/about` | `web_about_get` | QGM2-关于 |
| POST | `/templates/preview_image` | `web_templates_preview_image` | QGM2-图片模板预览 |
| POST | `/approval/save` | `web_approval_save` | QGM2-新建或修改自动审批策略 |
| POST | `/approval/whitelist` | `web_approval_whitelist` | QGM2-增删自动审批白名单 |
| POST | `/backup/delete` | `web_backup_delete` | QGM2-删除备份 |
| POST | `/backup/import` | `web_backup_import` | QGM2-导入备份文件 |
| GET | `/backup/export` | `web_backup_export` | QGM2-导出下载备份 |
| GET | `/rules/templates` | `web_rules_templates` | QGM2-群规模板列表 |
| POST | `/rules/apply_template` | `web_rules_apply_template` | QGM2-套用群规模板 |
| POST | `/lexicons/import` | `web_lexicons_import` | QGM2-导入1.20词库JSON |
| GET | `/lexicons/export_all` | `web_lexicons_export_all` | QGM2-导出全部词库JSON |
| POST | `/audit_log/delete` | `web_audit_log_delete` | QGM2-删除单条审计记录 |
| POST | `/audit_log/clear` | `web_audit_log_clear` | QGM2-按筛选或全部清理审计日志 |
| GET | `/todo/list` | `web_todo_list` | QGM2-待办队列列表 |
| POST | `/todo/resolve` | `web_todo_resolve` | QGM2-处理待办项 |
| GET | `/providers` | `web_providers_get` | QGM2-AstrBot已配置模型列表 |
| GET | `/stats/model` | `web_stats_model` | QGM2-模型与缓存统计 |
| GET | `/ui_state` | `web_ui_state_get` | QGM2-读取界面UI状态 |
| POST | `/ui_state/set` | `web_ui_state_set` | QGM2-保存界面UI状态 |
