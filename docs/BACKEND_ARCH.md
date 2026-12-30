# QQ官机群管理 2.0 — 后端架构说明

## 当前阶段（阶段 1 已完成）

目标：先把可维护性拉起来，保持 2.0 现有行为与数据库兼容；1.x 迁移和日志完善不作为当前重点。

### 目录职责

```text
main.py                         # AstrBot 插件入口：生命周期、注册装饰器、装配；命令/消息核心逻辑待下一阶段继续外迁
qgm2/app/
  runtime_mixin.py              # 仅聚合以下三个 mixin
  message_ingest_mixin.py       # 群消息接收与记忆
  moderation_mixin.py           # 审核、举报/证据、模型/视觉/语音、处罚
  template_sending_mixin.py     # 模板发送、图片/媒体降级
  appeal_button_mixin.py        # 申诉通知、按钮处理
  qq_events_mixin.py            # QQ 原始事件、成员解析、日志/缓存/辅助
  guards.py                     # 统一平台白名单 + 仅 QQ 官方平台 + bot_client 归属判断
  tasks.py                      # 后台任务 mixin：日报、审批轮询、定时清理
qgm2/interfaces/astrbot/
  command_impls.py              # /群管 命令实现（main 中保留薄装饰器包装）
  web_handlers.py               # Web API 实现（110 个注册接口），供 web/routes.py 调用
qgm2/adapters/astrbot/
  profile_hook_mixin.py         # 成员头像/昵称采集（由 qq_events 在已启用实例 parser 链中调用）
  qq_events.py                  # QQ 原始事件解析
  qq_api.py                     # QQ 官方 REST API 封装
  platforms.py                  # 平台实例/客户端解析
qgm2/adapters/web/routes.py     # Web API 路由注册（唯一路由清单）
qgm2/core/                      # 纯核心逻辑，不允许 import astrbot
  common.py                     # 公共常量与格式化（@、验证信息、openid 短化等）
  storage.py                    # 30 行门面，仅组合 repository mixins
  repositories/                 # 连接/迁移/群/成员/词库/审核/模板等 repository
docs/WEB_API_CONTRACT.md        # 前后端接口契约清单
```

### 统一访问守卫（必须遵守）

所有入口必须先经过：

```python
from qgm2.app.guards import is_plugin_allowed_for_platform
```

规则：

1. 该实例的 AstrBot 配置 `plugin_set` 必须包含 `astrbot_plugin_qq_group_manager` 或 `*`
2. `disabled_plugins` 包含本插件时拒绝
3. 平台必须是 `qq_official` / `qq_official_webhook`
4. 已接入守卫的入口：群消息、QQ 原始事件、raw 头像 hook、模板发送、审批轮询、日报任务

### 本轮结构变化

- `main.py` 从 5835 行降到 422 行（薄入口）
- Web API 110 个注册接口（111 个 web_ 方法）全部迁出到 `qgm2/interfaces/astrbot/web_handlers.py`
- 后台任务 6 个方法迁到 `qgm2/app/tasks.py`
- 26 个 `/群管` 命令实现迁到 `qgm2/interfaces/astrbot/command_impls.py`，main 仅保留装饰器与转发包装
- 50 个事件/消息/模板/审核运行辅助方法迁到 `qgm2/app/runtime_mixin.py`
- `on_group_message`、`on_qgm2_button` 在 main 保留装饰器薄包装，实际实现迁入 `runtime_mixin.py`
- 修正 `/群管 通过` 命令装饰器误挂在 `_resolve_approval_target` 上的问题
- 头像采集迁移到 `qgm2/adapters/astrbot/profile_hook_mixin.py`，不再使用全局 BotWebSocket 钩子
- 白名单/平台校验集中到 `qgm2/app/guards.py`
- 公共格式化函数集中到 `qgm2/core/common.py`

### 已移除的 1.x 兼容入口

- 自动导入旧版 `astrbot_plugin_qq_group_manager/lexicons`
- `/migration/preview`、`/migration/import`、`/legacy` Web API
- 已删除核心迁移文件：`qgm2/core/migration.py`、`migration_service.py`、`config_migration.py` 及对应迁移测试

### 下一阶段（待做）

1. 拆命令处理器：保留 `main.py` 薄装饰器，实现下沉到 `qgm2/interfaces/astrbot/commands/*.py` 与 service
2. 拆消息审核/通知/模板发送链路
3. 拆 `storage.py` 为数据库连接 + repository
4. 按用户要求删除 1.x 迁移入口/服务/legacy 页面
5. 前端按 `docs/WEB_API_CONTRACT.md` 重写

## 前端（本轮）

- `views/qgm2` 已按 AstrBot Plugin Page 规范重写：只通过 `window.AstrBotPluginView` bridge 调用后端，不直接访问 Cookie/LocalStorage/父页面 DOM。
- 主题由宿主注入的 `--astrbot-color-*` tokens 与 `data-theme` 驱动；静态资源均使用相对路径。
- 页面只展示真实 API/QQ 官方事件字段，移除 1.x OneBot 设计中的群号、QQ 等级、账号年龄、共同群聊、Webhook/私聊通知、隐藏消息、健康分等不可得能力。


## 钩子与事件监听器清单（收尾审计）

### AstrBot 官方入口（由框架按 per-bot 配置过滤）

| 入口 | 类型 | 说明 |
|---|---|---|
| `on_group_message` | 群消息事件 | 先经 `event.plugins_name` 与 `_is_plugin_allowed_for_platform` 双重检查 |
| `/群管` 命令组 | 命令 | AstrBot 触发后执行，`_traced_command` 统一中文日志 |
| `on_qgm2_button` | 按钮交互 | `INTERACTION_CREATE`，走 `_button_action` |
| `qgm2/adapters/web/routes.py` | Plugin Page Web API | 只通过 Bridge 调用；写接口做兜底审计，所有入口校验管理员/参数 |

### botpy / QQ 官方补充钩子（插件侧）

| 位置 | 钩子 | 隔离/兼容方式 |
|---|---|---|
| `qgm2/adapters/astrbot/qq_events.py` + `profile_hook_mixin.py` | `state.parsers[group_at_message_create / group_message_create]` 链式包装 | **不使用全局 BotWebSocket.on_message 包装**；只在已启用实例上链式调用原生 parser 并采集原始 author 头像/昵称；未启用实例完全不注入 |
| `qgm2/adapters/astrbot/qq_events.py` | `state.parsers[group_member_add / group_member_remove / group_join_request / group_member_role_update]` | **只对白名单启用且为 QQ 官方的实例注入**；不覆盖旧 parser：先调用旧 parser（例如 1.x），再通过链式 client handler 调本插件；重复安装复用 wrapper；terminate 恢复原 parser |
| `qgm2/adapters/astrbot/qq_events.py` | `client.on_group_member_add / member_remove / join_request / role_update` | 链式 wrapper：先 await 原 handler，再调本插件；异常隔离；未启用实例不安装 |
| `qgm2/adapters/astrbot/qq_events.py` | `client.on_group_add_robot / group_del_robot` | botpy 原生 parser 不改；只链式追加 handler，保留旧插件 handler |
| `qgm2/app/tasks.py` | `_report_loop` / `_run_approval_poll` / `_cleanup_loop` | 后台任务，遍历前先校验白名单 + QQ 官方平台 |

### 官方白名单隔离机制对照

- AstrBot 在 `waking_check` 阶段用本次会话生效配置（`umo` 路由 → abconf）读取：
  - `plugin_set`：`["*"]` 表示全部；否则列表内插件才启用
  - `disabled_plugins`：命中即禁用
  - 组合后写入 `event.plugins_name`，handler filter 据此过滤
- 官方事件处理器因此无需手写白名单；但本插件还有 **raw hook / 后台任务 / 手动事件补丁**，它们没有 `event`，所以统一调用 `qgm2/app/guards.py`，使用与官方相同的 `context.get_config(umo=f"{platform_id}:GroupMessage:0")` 读取 `plugin_set` / `disabled_plugins`，并额外限定 QQ 官方平台。
- **未启用本插件的机器人实例**：不注入任何 botpy parser/client handler；profile hook 只监听但立刻跳过；后台任务跳过；普通事件由 AstrBot 框架先过滤。
