# 更新日志

> ## ⚠️ 升级提醒
>
> 当前版本 **2.0.325.3** 是 2.0 系列比较稳定的版本，但**并非绝对稳定，仍可能存在问题**。  
> 升级前请先备份 `data/plugin_data/astrbot_plugin_qq_group_manager/`（以及旧版数据目录与 AstrBot 配置）。  
> 2.0 使用 SQLite `qgm2.sqlite3` 存储，首次启动会自动适配迁移旧版 1.x 数据（只补缺失，不覆盖已有 2.0 数据），旧 JSON 文件建议保留作备份。  
> **如若在使用中发现问题，请及时反馈**（GitHub Issue 或 README 中的反馈渠道），并附上：插件版本、AstrBot 版本、平台类型、复现步骤与脱敏日志。

## 2.0.325.3

- **AstrBot 4.26.0 插件 Page 兼容**：
  - 增加 `pages/qgm2` 兼容目录（4.26 仅扫描 `pages/<name>/index.html`；4.30 优先 `views/`、`pages/` 作为别名）
  - 前端 Bridge 兼容 `window.AstrBotPluginView || window.AstrBotPluginPage`（4.26 bridge 暴露 `AstrBotPluginPage`）
  - 修复 `index.html` 引用 `logo.jpg` 但实际文件为 `logo.png` 导致的 404
- 已在 AstrBot 4.26.0 独立实例实测：
  - 插件加载 `version=2.0.325.3 checks=25 bad=1（仅首次备份警告）`
  - 插件 Page 可打开，渲染 17 页导航与总览
  - status / settings / templates / data_files / docs/list API 全部 200
- 功能逻辑与 2.0.325.2 一致

## 2.0.325.2

- **兼容 AstrBot 4.26.0 最低版本加载**：主类由 `QQGroupManagerV2` 重命名为 `QQGroupManagerPlugin`（AstrBot 4.26 加载器只识别类名以 `Plugin` 结尾或名为 `Main` 的类）
- **修复插件市场静态导入图不完整（import_graph_incomplete）**：插件根目录新增 `__init__.py`，使根目录成为标准 Python 包，`main.py` 中 `from .qgm2...` 相对导入可被静态导入图分析解析
- 功能逻辑与 2.0.325.1 一致

## 2.0.325.1

- **修复安装包遗漏文件**：此前 2.0.325 Release 安装包打包白名单遗漏了 `qgm2/core/template_defaults.json`、`qgm2/core/template_formats_default.json`，导致 AstrBot 上传安装时加载插件报 `No such file or directory`；本版本重新打包并补齐全部运行时文件
- 打包流程增加「压缩包内容 vs 源码运行时目录」全量缺失对比与导入加载自检
- 版本号更新为 `2.0.325.1`（功能逻辑与 2.0.325 一致）

## 2.0 与 1.x 的主要区别

> 说明：1.x 已经具备多来源审核（关键词/词库/正则/变体/模型/视觉/语音/文件）、智能分级处罚、禁言/撤回/踢人/撤销处罚、处罚申诉、入群审批与自动审批、成员档案、群规、词库、通知模板、统一记录、备份与审计等能力。2.0 不是从零新增这些功能，而是在保留业务能力的基础上做了底座重写、控制台重构、迁移适配与若干行为修复。下表只列真正变化的部分。

| 维度 | 1.20.x | 2.0.325 |
| --- | --- | --- |
| 数据存储 | JSON / JSONL 多文件 | 单个 SQLite `qgm2.sqlite3`（+日志/备份/证据/模板目录） |
| 代码架构 | `main.py` 约 5800 行 + 若干扁平模块 | `qgm2/core` / `app` / `adapters` / `interfaces` 分层，`main.py` 约 470 行仅入口与命令注册 |
| 控制台 | 旧 Dashboard 单页面结构 | AstrBot Plugin Page 沙箱内重写的 17 页控制台；新增「设置总览」「数据文件」「文档中心」三页 |
| 1.x 数据升级 | 仅支持 1.x 自己的备份/导入 | 首次启动自动适配 1.x JSON/JSONL（支持原地覆盖升级同目录）；支持在「数据文件」页上传旧版备份 `.zip` 或 JSON/JSONL 自动映射 |
| 设置管理 | 有配置 schema，但无可视化汇总 | 重新整理为 57 全局 + 51 本群设置；新增「设置总览」只读汇总 108 项；词库启用改图形化多选；枚举值中文化 |
| 通知模板 | 已有模板与每群覆盖 | 模板系统重构：99 个默认模板、全局+本群覆盖、文本/Markdown/图片(HTML/URL/本地)、变量提示/示例预览、图片+正文合并发送（有公网 URL 时走 Markdown 图文，否则媒体+content 单条） |
| 综合审核测试 | 主要是文本语义测试 | 新增「综合审核测试」：支持文本/图片/语音/文件上传，按本群开启来源实测，并可模拟前科次数查看智能分级处罚方案（不执行、不入库） |
| 举报与证据 | 已有举报与证据能力 | 多模态引用解析修复；举报图片始终保存证据（不再受历史 `evidence_enabled=false` 影响）；证据文件改为可读命名；模型初判未违规/未完成在开启人工复核时也进入待办并给出明确回执 |
| 入群审批通知 | 轮询路径可绕过通知开关（Issue #4） | 事件/轮询/自动通过统一门控 `approval_notify_group`；双关早退（不请求 QQ 接口、不落库不堆积）；轮询简化为单设置 `approval_poll_seconds`；`join_requests.notified` 失败重试；按钮 ID 纯字母数字修复 |
| 生命周期 | 停用后钩子/任务可能残留 | 停用/卸载/重载取消全部后台任务、还原 parser/client handler、关闭 SSE；未启用实例不注入钩子；白名单运行中关闭立即拦截 |
| 日志与审计 | 已有日志/审计 | 重做中文结构化日志；审计表新增结构化列；新增审计 SSE、运行诊断自动刷新；统一使用 AstrBot 配置时区 |
| 存储与内存 | 无总占用上限 | 新增 `storage_max_mb` 累计占用上限与分级清理、`backup_max_count` 备份上限、有界常驻缓存；自检与 `/status` 展示进程 RSS |
| 自检修复 | 已有数据健康/修复 | 新增备份前自动备份、修复动作与残留项展示；修复保留内部迁移标记 `migration_v1_done`，避免修复后重启又重跑迁移 |
| 文档 | README + GUIDE + 运维/治理文档 | 重写 README/GUIDE/CHANGELOG 与 Issue 模板；文档中心动态收录 `docs/*.md`、根目录协作文档与词库声明（除 README/CHANGELOG） |

## 2.0.325

首个 2.0 正式版本。

### 新增与重构

- SQLite 底座（`qgm2.sqlite3`），替代 1.x JSON/JSONL 文件存储
- 后端模块化：`qgm2/core`、`qgm2/app`、`qgm2/adapters`、`qgm2/interfaces`；`main.py` 仅保留入口与命令注册
- 17 页 AstrBot Plugin Page 控制台：总览、内容审核、记录与申诉、证据库、成员档案、群规、群管理、群设置、入群审批、自动审批、通知模板、词库、日志、系统、文档中心、设置总览、数据文件
- 57 项全局设置 + 51 项本群设置，schema 驱动、搜索/分组/校验/保存保护；支持设置总览与图形化词库多选
- 99 个默认可覆盖通知模板（全局默认 + 本群覆盖），支持文本/Markdown/图片 HTML、变量 chip、示例预览、HTML 示例变量替换

### 审核与处置

- 关键词/词库/正则/变体检测/模型语义/图片视觉/语音转写/文件文本多来源审核
- 智能分级处罚（严重度+前科次数+置信度），修正 `smart_tier_bump_at=0` 语义与升档文案
- 综合审核测试台：支持文本、图片、语音、文件上传与前科次数模拟，按本群开启来源实测并输出智能分级方案（不执行、不写记录）
- 举报链路：引用文字/图片/语音/文件解析与 URL 归一化；证据图片始终存证；待办人工复核；网页复核回执模板化
- 关闭入群审批通知后轮询/事件/自动通过均不推送；双关早退不请求 QQ 接口、不堆积待办（Issue #4）
- 轮询单设置 `approval_poll_seconds`（0=关闭，>0=间隔秒）；`join_requests.notified` 失败重试
- 停用/卸载完整清理：任务取消、钩子还原、SSE 关闭、未启用实例不注入

### 数据与运维

- 1.x → 2.0 自动数据适配（含原地覆盖升级同目录）与旧版备份 zip/JSON 上传映射；修正群名与群 openid 校验
- 备份：自动备份数量上限 `backup_max_count`、存储累计上限 `storage_max_mb`（分级清理旧日志/备份/证据/审计/判定）
- 证据文件可读重命名：`日期/report_时分秒_群尾号_成员尾号_v判定ID_哈希.ext`
- 自检修复保留内部设置标记（`migration_v1_done`），修复动作与残留项明确展示
- 内存治理：有界近期消息缓存、举报频率表、审批缓存、限流表；自检与 `/status` 展示进程 RSS
- 统一使用 AstrBot 配置时区
- 文档中心动态收录全部文档（除 README/CHANGELOG）
