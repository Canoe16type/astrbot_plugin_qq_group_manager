# QQ官机群管理

> **QQ 官方机器人专用群管理插件：内容审核 + 入群审批 + 成员管理 + Web 控制台。**

[![Issue](https://img.shields.io/badge/Issue-Submit%20feedback-2ea44f)](https://github.com/Canoe16type/astrbot_plugin_qq_group_manager/issues/new/choose)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![version](https://img.shields.io/badge/version-2.0.450-blue.svg)](CHANGELOG.md)
[![AstrBot](https://img.shields.io/badge/AstrBot-4.26%20~%204.x-6f42c1.svg)](#环境要求)
[![platform](https://img.shields.io/badge/platform-qq__official-1f72c4.svg)](#环境要求)
[![tests](https://img.shields.io/badge/tests-165%20passed-63e6c1.svg)](#开发与测试)

<p align="center">
  <img src="https://count.getloli.com/get/@canoe16-qgm?theme=moebooru" alt="Moe Counter" />
</p>

> 本插件由 AI 辅助制作并由真人实测；受人类开发者与 AI 模型的局限性影响，部分场景仍可能存在问题。如遇到问题，请通过 README 末尾的反馈方式告诉我们。


## 功能一览

### 内容审核

- **多来源审核**：关键词、本群词库、正则、变体检测（形近字/缩写/模糊）、模型语义、图片视觉、语音转写、文件文本
- **本群开关**：每群可单独开关各审核来源、试运行、处置动作、豁免白名单
- **智能分级处罚**：按严重程度 + 前科次数 + 置信度决定警告 / 撤回 / 禁言 / 人工复核 / 不处罚；也可关闭改用群固定动作
- **综合审核测试**：输入文本或上传图片/语音/文件，按当前开启来源实测；支持填写模拟前科次数查看智能分级结果

### 举报与复核

- 引用消息发送 `/群管 举报`，支持文字、图片、语音、文件
- 举报图片始终存证，证据库可查看图片、大小与批量清理
- 可开启「举报一律人工复核」：模型初判未违规或未完成也会进入待办，由管理员复核
- 待办页签支持仅提醒 / 撤回 / 禁言 / 撤回并禁言 / 忽略，复核结果按模板回执

### 入群审批

- 新入群申请推到群里，带「通过 / 拒绝」按钮，也可用 `/群管 审批 / 通过 / 拒绝`
- 通知总开关、按钮开关、按钮权限、待处理上限、审批日报均可按群配置
- 支持事件 + 轮询双通道，轮询只用一个 `approval_poll_seconds` 设置（0=关闭）
- 自动审批：策略列表 / 创建 / 更新 / 启停 / 删除 / 白名单 / 执行

### 处罚与申诉

- 禁言、解除禁言、撤回消息、踢人、撤销处罚
- 处罚申诉开关、次数限制、通过 / 驳回；申诉通过自动撤销处罚并排除前科
- 判定、禁言、撤回、踢人、申诉统一记录，可按成员/群/类型查询

### 成员、群规、词库

- 成员档案：头像、昵称、群昵称、QQ 群主/管理员角色、AstrBot 管理员/本群管理员标记、进退群次数、备注
- 群规：列表、模板、添加、设置、启用、停用、删除、清空
- 词库：全局词库图形化多选、导入 / 导出 / 测试 / 启停 / 重命名、上游更新

### 通知模板

- 100 个默认可覆盖模板：全局默认 + 本群覆盖
- 支持文本 / Markdown / 图片（URL、本地路径、HTML）
- 每模板有当前变量与固定通用变量区，支持示例预览；图片 + 正文支持合并为 Markdown 图文或媒体消息

### 控制台（17 页）

`总览 / 内容审核 / 记录与申诉 / 证据库 / 成员档案 / 群规 / 群管理 / 群设置 / 入群审批 / 自动审批 / 通知模板 / 词库 / 日志 / 系统 / 文档中心 / 设置总览 / 数据文件`

- 作用域明确区分：全局 / 当前群 / 当前机器人 / 全局 + 当前群覆盖
- 57 项全局设置 + 51 项本群设置，支持搜索、分组、校验、设置总览与保存保护
- 日志：中文结构化日志、审计 SSE、按天筛选/删除、运行诊断自动刷新

### 数据、备份与迁移

- SQLite 底座 `qgm2.sqlite3` + 日志/备份/证据/模板目录
- 自动备份、备份数量上限 `backup_max_count`、存储总量上限 `storage_max_mb`（超限分级清理旧日志/备份/证据/审计/判定）
- 1.x → 2.0 自动迁移（含原地覆盖升级同目录）；也支持在「数据文件」页上传旧版备份 zip / JSON / JSONL 自动映射
- 自检与一键修复（保留内部迁移标记，展示修复动作与剩余项）

### 文档中心

- 自动收录除 `README.md`、`CHANGELOG.md` 外的全部项目文档：完全指南、Issue #4 修复说明、后端架构、Web API 契约、协作文档、词库声明

## 环境要求

- AstrBot `4.26 ~ 4.x`
- Python 3.12
- 平台：`qq_official` / `qq_official_webhook`
- 机器人需为群管理员并具备对应 QQ 官方接口权限

## 安装

1. 将本目录放入 `data/plugins/astrbot_plugin_qq_group_manager/`
2. 在机器人实例插件白名单启用 `astrbot_plugin_qq_group_manager`
3. 重载 AstrBot
4. 群内 `/群管 帮助` 或打开插件页控制台

## 常用指令

完整参数以 `/群管 帮助` 为准。

```text
/群管 帮助 / 状态 / 自检 / 审核 / 设置
/群管 举报                         引用消息后发送
/群管 审批 / 通过 <openid> / 拒绝 <openid> [理由]
/群管 禁言 <openid> <分钟> / 解除 <openid>
/群管 撤回 <消息ID> / 踢人 <openid...>
/群管 撤销 <处罚ID> [理由]
/群管 记录 / 申诉 / 申诉列表
/群管 成员 / 群规 / 词库 / 自动审批
/群管 模板 / 模板设置 / 模板发送 <key>
/群管 备份 / 群信息 / 审计 / 管理登记
```

## 数据与隐私

- 数据仅保存在本机 `data/plugin_data/astrbot_plugin_qq_group_manager/`
- 主库 `qgm2.sqlite3`、日志 `logs/`、备份 `backups/`、证据 `evidence/`、模板 `templates/`
- 数据文件页支持查看大小、单文件删除、一键清空（删除主库会重建空库）

## 从 1.x 升级

- 首次启动检测到旧数据目录（含原地覆盖升级同目录）自动迁移；只补缺失，不覆盖已有 2.0 数据
- 也可在「数据文件」页上传旧版备份 `.zip` 或 `.json/.jsonl` 自动映射导入
- 升级差异见 [CHANGELOG.md](CHANGELOG.md)

## 常见问题

<details>
<summary>机器人收不到入群申请通知？</summary>
检查本群 <code>approval_notify_group</code> 是否开启；需要轮询时设置全局 <code>approval_poll_seconds &gt; 0</code>（0=只靠事件），并确认 <code>enable_approval</code> 开启。
</details>

<details>
<summary>为什么模型说未违规，举报还是进了人工复核？</summary>
本群开启了「举报一律人工复核（report_manual_review）」，模型初判正常或未完成也会进入待办等待管理员确认。
</details>

<details>
<summary>图片模板为什么没有走 Markdown？</summary>
图片有公网 URL 且正文非空时走 QQ Markdown 图文消息；HTML 本地渲染或本地图片无公网 URL 时回退媒体消息 + 正文合并发送。
</details>

<details>
<summary>证据库为什么没有图片？</summary>
举报图片始终保存（需下载成功）；自动审核证据由本群 <code>evidence_enabled</code> 控制。
</details>

## 开发与测试

- 模块分层：`qgm2/core` / `qgm2/app` / `qgm2/adapters` / `qgm2/interfaces`，`main.py` 仅保留入口与命令注册
- 前端：`views/qgm2/` 原生 ES Modules，走 AstrBot Plugin Page Bridge
- 测试：`python -m unittest discover -s tests -t tests`（当前 165 项通过，1 项按环境跳过）
- CI：pyflakes、schema 校验、卫生检查、单测

## 更多文档

文档中心自动收录全部项目文档（除 README / CHANGELOG）：

- [docs/GUIDE.md](docs/GUIDE.md) — 2.0 完全指南
- [docs/ISSUE-4-2.0-FIX.md](docs/ISSUE-4-2.0-FIX.md) — Issue #4 修复与举措
- [docs/BACKEND_ARCH.md](docs/BACKEND_ARCH.md) — 后端架构
- [docs/WEB_API_CONTRACT.md](docs/WEB_API_CONTRACT.md) — Web API 契约
- [CHANGELOG.md](CHANGELOG.md) — 更新日志
- [CONTRIBUTING.md](CONTRIBUTING.md) / [SECURITY.md](SECURITY.md) / [SUPPORT.md](SUPPORT.md) / [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)

## 反馈

- Bug / 功能建议：[GitHub Issues](https://github.com/Canoe16type/astrbot_plugin_qq_group_manager/issues)
- 其他 / 不想公开：`oc16games@outlook.com`
- 网络无法访问 GitHub：[腾讯文档反馈收集](https://docs.qq.com/form/page/DWGVkZ3B0WnhubFNX)

反馈时带上：插件版本、AstrBot 版本、平台类型、复现步骤、脱敏日志。

## 许可证

代码 MIT，见 [LICENSE](LICENSE)。  
内置词库按上游许可证分发，完整声明见 [lexicons/THIRD_PARTY_NOTICES.md](lexicons/THIRD_PARTY_NOTICES.md)。

Copyright (c) 2026-2027 Canoe16type
