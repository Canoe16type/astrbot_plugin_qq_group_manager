# QQ官机群管理

> **QQ 官方机器人专用群管插件：举报审核 + Web 管理面板。**  
> 把群规、举报、处罚、入群审批、成员档案和操作记录收进一个插件、一套记录、一个面板。

[![Issue](https://img.shields.io/badge/Issue-Submit%20feedback-2ea44f)](https://github.com/Canoe16type/astrbot_plugin_qq_group_manager/issues/new/choose)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![version](https://img.shields.io/badge/version-1.16.1-blue.svg)](CHANGELOG.md)
[![AstrBot](https://img.shields.io/badge/AstrBot-4.24.1%20~%204.x-6f42c1.svg)](#环境要求)
[![platform](https://img.shields.io/badge/platform-qq__official-1f72c4.svg)](#环境要求)

<p align="center">
  <img src="https://count.getloli.com/get/@canoe16-qgm?theme=moebooru" alt="Moe Counter" />
</p>

> 反馈入口：[提交 Issue / 反馈](https://github.com/Canoe16type/astrbot_plugin_qq_group_manager/issues/new/choose)

> 🤖 **AI 辅助声明**：本插件的代码与文档由 AI 辅助生成，经人工审核与实测后发布。  
> 如有与描述不符的表现，请按下方[反馈](#反馈)告知。

## 目录

- [它能做什么](#它能做什么)
- [30 秒了解](#30-秒了解)
- [环境要求](#环境要求)
- [安装](#安装)
- [快速上手](#快速上手)
- [定位与边界](#定位与边界)
- [为什么是举报--web](#为什么是举报--web)
- [核心功能](#核心功能)
- [数据与隐私](#数据与隐私)
- [常见问题](#常见问题)
- [更多文档](#更多文档)

## 它能做什么

| 功能 | 一句话说明 |
| --- | --- |
| **举报审核** | 成员引用消息发 `/群管 举报`，按关键词、变体、模型、群规判断并处置 |
| **禁言 / 撤回 / 踢人** | 多时长禁言、解除、名单；引用撤回或按 ID 撤回；踢人成功失败留档 |
| **入群审批** | 入群申请推到群里，带「通过 / 拒绝」按钮，也可用 `/群管 审批` |
| **成员档案** | 保存 `openid ↔ 昵称/备注`，统计入群/退群次数，退群通知带当天序号 |
| **统一记录** | `/群管 记录` 查判定/禁言/撤回/踢人；普通成员可查自己的记录 |
| **Web 面板** | 状态、群列表、群规、词典、记录、日志、设置都在一个面板里 |
| **消息模板** | 审核、欢迎、退群、审批等话术统一在「设置 → 消息模板」 |
| **数据备份** | 分类备份/导入/导出/恢复，升级前自动备份，含插件设置与消息模板 |
| **使用指南** | 面板帮助中心内置完整 GUIDE 阅读器，数据迁移检查可只读扫描旧文件 |
| **词库与变体** | 内置/自定义词库、白名单、命中测试；变体只做关键词兜底 |

## 30 秒了解

- 群内：成员举报、管理员快速处罚
- 群外：面板查记录、处理待办、撤销误判、改模板
- 所有处罚有记录 ID，可追溯、可撤销
- 只支持 QQ 官方机器人（`qq_official` / `qq_official_webhook`）
- 不改 AstrBot 本体，不新增额外 pip 依赖（`aiohttp` 由 AstrBot 提供）

## 环境要求

| 项目 | 要求 |
| --- | --- |
| AstrBot | **4.24.1 及以上**（插件 Page 最低版本） |
| 推荐 | **4.25.3 及以上**（侧边栏入口、主题同步更完整） |
| 群昵称 | **4.30.0 及以上** |
| 平台 | `qq_official` 或 `qq_official_webhook` |
| 依赖 | 不新增额外 pip 包；`aiohttp` 由 AstrBot 提供 |

> 4.24.1 以前无法体验完整面板，**不予推荐**。

## 安装

1. AstrBot 插件市场搜索「QQ官机群管理」安装；
   或把 Release zip 解压到 `data/plugins/astrbot_plugin_qq_group_manager/`
2. 启用 QQ 官方机器人适配器
3. 群主在 **手机 QQ** 和 **q.qq.com** 两处开启需要的群管理能力
4. AstrBot 面板 → 插件 → **QQ官机群管理**

> 首次开启「群成员事件」会触发一次受控重连，机器人可能短暂断连几秒到十几秒，建议避开活跃时段。

## 快速上手

| 场景 | 指令 |
| --- | --- |
| 查看帮助 | `/群管 帮助` |
| 举报违规 | 先引用消息，再发 `/群管 举报` |
| 禁言 | `/群管 禁言 @某人 10分钟 刷屏` |
| 解除禁言 | `/群管 禁言 解除 @某人` |
| 审批入群 | `/群管 审批 通过 1` |
| 踢人 | `/群管 踢人 @某人 理由` |
| 查他人记录 | `/群管 记录 判定 @某人 10` |
| 查自己的记录 | `/群管 记录 我的` |
| 按 ID 撤销 | `/群管 撤销 V12 [理由]` |
| 撤销最近一次 | `/群管 撤销 @某人 [理由]` |

## 定位与边界

### 定位

- **QQ 官方机器人专属**：只支持 `qq_official` / `qq_official_webhook`
- **群管工具**：围绕群规、举报、处罚、审批、成员和记录
- **举报 + Web 双核心**：群内举报，群外面板管理
- **一站式**：把 QQ 官机可用的群管能力集中在一个插件里
- **可追溯**：操作有记录、有 ID、有详情，可撤销

### 兼容性

| 项目 | 支持情况 |
| --- | --- |
| AstrBot 4.24.1+ | ✅ 基础可用 |
| AstrBot 4.25.3+ | ✅ 推荐（侧边栏入口、主题同步） |
| AstrBot 4.30.0+ | ✅ 群昵称完整支持 |
| `qq_official` / `qq_official_webhook` | ✅ |
| OneBot / NapCat / Lagrange / go-cqhttp | ❌ 不支持 |
| 其他聊天平台的群管适配 | ❌ 不支持 |
| WebUI 管理面板 | ✅ |
| 额外 pip 依赖 | ✅ 不需要额外安装；`aiohttp` 由 AstrBot 提供 |
| 修改 AstrBot 本体 | ❌ 不需要 |

### 不在范围内

本插件只处理 QQ 官方机器人的群管。  
不包含非群管模块；如果需求超出群管范围，不建议用本插件硬做。

## 为什么是“举报 + Web”

QQ 官机的群管操作发生在两个地方：

- **群内**：成员举报、管理员快速处罚
- **群外**：查记录、看统计、改配置、处理待办

很多工具只做其中一半。本插件把两条线接起来：

1. 群内用 `/群管 举报` 触发审核和处置
2. 群外在面板查全貌、处理待办、撤销误判、改模板和词库

### 举报审核流程

```mermaid
flowchart TD
    A[成员引用违规消息] --> B[/群管 举报/]
    B --> C{关键词 / 变体 / 模型 / 群规}
    C -->|明确或高危| D[撤回 / 禁言]
    C -->|低置信或异常| E[进入待办]
    D --> F[写入插件处理记录]
    E --> F
    F --> G[面板查看详情 / 按 ID 撤销 / 导出 CSV]
```

### Web 面板结构

| 页签 | 用途 | 关键入口 |
| --- | --- | --- |
| 概览 | 运行状态、机器人平台、今日数据 | 首屏 |
| 群管 | 群列表、当前禁言、入群申请 | 群列表 → 选群 |
| 成员档案 | 昵称/备注、入群/退群次数 | 成员列表 |
| 群规审核 | 群规、举报设置、判定与试跑 | 审核维度 / 待办 |
| 词典 | 内置/自定义词库、白名单、命中测试 | 词库列表 |
| 记录 | 判定/禁言/撤回/踢人统一记录 | 插件处理记录 |
| 日志 | 插件运行日志 | 日志列表 |
| 设置 | 消息模板、审核维度、处罚策略 | 消息模板 |

## 核心功能

### 举报审核

- 引用消息后 `/群管 举报`，所有成员可用
- 关键词、变体、模型、群规多维度
- 可配置置信度、试运行、待办
- 高风险语义在证据命中原文时自动处罚
- 低置信/异常记录进入待办，不自动误罚

### 处罚

- 多时长禁言、解除、当前名单
- 踢人：单次最多 20 人，成功/失败留档
- 撤回：引用消息或按消息 ID
- 所有处罚生成记录 ID，可撤销

### 入群审批

- 入群申请推送到群，带「通过 / 拒绝」按钮
- 支持 `/群管 审批` 批量查看和处理
- 拒绝可带理由
- 审批结果可追溯

### 成员档案

- 保存 `member_openid ↔ 昵称/备注`
- 记录入群次数、退群次数、最近时间
- 退群通知显示「今天第 N 个退群成员」
- 多次入群/多次退群使用不同模板
- 自动删除档案时，次数统计仍保留

### 统一记录

- `/群管 记录 判定|禁言|撤回|踢人`
- `/群管 记录 我的`：普通成员查自己的记录
- `/群管 记录 详情 V12`
- 面板按群筛选、分页、看详情、导出 CSV
- 记录 ID 前缀：`V` 判定、`M` 禁言、`R` 撤回、`K` 踢人

### 消息模板

- 审核回执、欢迎、退群、审批、日报等统一在「设置 → 消息模板」
- 按审核/记录/禁言/撤回/踢人/审批/欢迎/成员等分类折叠
- 支持 Markdown 表格和代码块
- 模板变量有完整说明

### 词库与变体

- 内置公开上游词库 + 本群自定义词库
- 支持白名单、命中测试
- 变体检测覆盖拼音、形近、缩写
- 变体只作为关键词兜底，不自动禁言

### 可观测

- 判定记录保存模型、Token、缓存命中、耗时
- 群规审核 → 判定记录按群显示今日用量表
- 保留 `mod_verdicts.jsonl`、`mute_history.json` 等原始记录
- 日志可按插件/群过滤

## 数据与隐私

- 数据只存在本机插件目录，不上传第三方服务
- 判定、禁言、撤回、踢人记录按群保存
- 成员档案只保存昵称、备注和次数，不保存聊天原文
- 内置词库来自公开上游，来源/许可证见 [lexicons/THIRD_PARTY_NOTICES.md](lexicons/THIRD_PARTY_NOTICES.md)

## 常见问题

<details>
<summary>面板没有入口 / 显示空白？</summary>
确认 AstrBot **4.24.1 及以上**并重载插件；4.25.3 起侧边栏入口更完整。
</details>

<details>
<summary>为什么看不到其他管理员的撤回/禁言？</summary>
QQ 官机没有对应事件，插件只能记录自己执行的操作。
</details>

<details>
<summary>判定记录没有 Token/用量？</summary>
旧记录未保存 usage，或当前模型 provider 未返回 usage。
</details>

<details>
<summary>成员昵称不显示？</summary>
需要 AstrBot **4.30.0 及以上**。
</details>

<details>
<summary>退群次数会被清空吗？</summary>
不会；次数保存在 `member_stats.json`，自动删档案也不丢。
</details>

## 升级与备份

从 1.14 起，后续版本升级会自动备份；首次从 1.13 升级请先手动备份。也可在 **设置 → 数据备份** 创建/导出/恢复。

手动备份目录：

```text
data/plugin_data/astrbot_plugin_qq_group_manager/
```

重点文件：

- `members.json` / `member_stats.json` / `member_daily_stats.json`
- `mod_verdicts.jsonl`
- `mute_history.json` / `recall_history.json` / `kick_history.json`

## 更多文档

- **[详细手册 docs/GUIDE.md](docs/GUIDE.md)**
- **[CHANGELOG.md](CHANGELOG.md)**
- **[SUPPORT.md](SUPPORT.md) / [SECURITY.md](SECURITY.md)**

## 反馈

- Bug / 功能建议：[GitHub Issues](https://github.com/Canoe16type/astrbot_plugin_qq_group_manager/issues)
- 其他 / 不想公开：`oc16games@outlook.com`
- 网络无法访问 GitHub：[腾讯文档反馈收集](https://docs.qq.com/form/page/DWGVkZ3B0WnhubFNX)

反馈时带上：插件版本、AstrBot 版本、平台类型、复现步骤、脱敏日志。

## 许可证

代码 MIT，见 [LICENSE](LICENSE)。  
内置词库按上游许可证分发，完整声明见 [lexicons/THIRD_PARTY_NOTICES.md](lexicons/THIRD_PARTY_NOTICES.md)。

Copyright (c) 2026 Canoe16type
