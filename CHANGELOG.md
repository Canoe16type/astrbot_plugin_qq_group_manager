# 更新日志

> ## ⚠️ 升级提醒
>
> 当前版本 **2.0.335** 是 2.0 系列比较稳定的版本，但**并非绝对稳定，仍可能存在问题**。  
> 升级前请先备份 `data/plugin_data/astrbot_plugin_qq_group_manager/`（以及旧版数据目录与 AstrBot 配置）。  
> 2.0 使用 SQLite `qgm2.sqlite3` 存储，首次启动会自动适配迁移旧版 1.x 数据（只补缺失，不覆盖已有 2.0 数据），旧 JSON 文件建议保留作备份。  
> **如若在使用中发现问题，请及时反馈**（GitHub Issue 或 README 中的反馈渠道），并附上：插件版本、AstrBot 版本、平台类型、复现步骤与脱敏日志。

## 2.0.335

本次版本号从 2.0.325 系列收口为 `2.0.335`，功能逻辑与 2.0.325 一致，集中包含 2.0.325 发布以来的修复：

- **安装包修复（原 2.0.325.1）**
  - 修复 2.0.325 安装包打包白名单遗漏 `qgm2/core/template_defaults.json`、`qgm2/core/template_formats_default.json`，导致 AstrBot 上传安装后加载报 `No such file or directory`
  - 打包增加压缩包 vs 源码运行时文件缺失对比、导入加载自检、隐私扫描
- **插件市场审核修复（原 2.0.325.2）**
  - 主类 `QQGroupManagerV2` → `QQGroupManagerPlugin`：AstrBot 4.26.0 加载器只识别类名以 `Plugin` 结尾或名为 `Main` 的类，修复“声明的最低版本无法加载”
  - 插件根目录新增 `__init__.py`，使根目录成为标准 Python 包，修复市场静态导入图 `import_graph_incomplete`
  - 最低支持版本声明保持 `astrbot_version: ">=4.26.0,<5"`
- **AstrBot 4.26.0 插件 Page 兼容（原 2.0.325.3）**
  - 新增 `pages/qgm2/` 兼容目录（4.26 只扫描 `pages/<name>/index.html`；4.30 仍优先 `views/`，不会重复页面）
  - 前端 Bridge 兼容 `window.AstrBotPluginView || window.AstrBotPluginPage`（4.26 暴露 `AstrBotPluginPage`）
  - 修复 `index.html` 引用 `logo.jpg` 实际为 `logo.png` 导致的 404
- **验证**
  - AstrBot 4.26.0 独立实例：插件加载成功，插件 Page 正常渲染 17 页导航与总览；status / settings / templates / data_files / docs/list API 全部 200
  - AstrBot 4.30.5 实例：上传安装、初始化、17 页控制台正常
  - 165 项单元测试通过（1 项按环境跳过），pyflakes 未定义/重复定义 0

> ⚠️ 仍提醒：2.0.335 是目前较稳定的版本，但并非绝对稳定，可能仍有未知问题；**建议先在测试群/测试实例验证，再用于生产环境**，发现问题请及时反馈。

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
