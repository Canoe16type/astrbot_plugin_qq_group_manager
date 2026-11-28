# QQ官机群管理

> AstrBot 的 **QQ 官方机器人**群管理插件：审核、禁言、撤回、踢人、入群审批、成员档案、统一记录和 WebUI 面板。
>
> 只支持 `qq_official` / `qq_official_webhook`；**不支持** OneBot、NapCat、Lagrange、go-cqhttp。零第三方 pip 依赖，不修改 AstrBot 本体。

> 🤖 **AI 辅助声明**：本插件的代码与文档由 AI 辅助生成，经人工审核与实测后发布。  
> 如有与描述不符的表现，请按下方[反馈](#反馈)告知。

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![version](https://img.shields.io/badge/version-1.10.0-blue.svg)](CHANGELOG.md)
[![AstrBot](https://img.shields.io/badge/AstrBot-4.24.1%20~%204.x-6f42c1.svg)](#环境要求)
[![platform](https://img.shields.io/badge/platform-qq__official-1f72c4.svg)](#环境要求)
[![Downloads](https://img.shields.io/github/downloads/Canoe16type/astrbot_plugin_qq_group_manager/total.svg)](https://github.com/Canoe16type/astrbot_plugin_qq_group_manager/releases)

## 它解决什么

QQ 官方机器人有群管 API，但缺少一套顺手的日常工具：

- 违规消息需要审核、撤回、处罚和留痕
- 入群申请需要按钮审批，而不是手动查
- 管理员在手机 QQ 上的撤回/禁言无法自动记录，需要明确边界
- 禁言、撤回、踢人、判定记录分散，排错和申诉困难

这个插件把这些收进一个面板，并给出可追溯的记录。

## 核心能力

- **群规审核**：引用消息发 `/群管 举报`；关键词 / 模型 / 变体 / 群规多维度判断，自动撤回/禁言/转待办
- **禁言 / 踢人 / 撤回**：多时长禁言、解除、名单；踢人留档；引用撤回或按 ID 撤回
- **入群审批**：入群申请推群通知，带「通过 / 拒绝」按钮；也可用 `/群管 审批`
- **成员档案**：`openid ↔ 昵称/备注`，记录入群/退群次数；退群通知含当天第 N 个
- **统一记录**：`/群管 记录` 查判定/禁言/撤回/踢人；普通成员可查自己的记录
- **消息模板**：审核话术、欢迎语、退群文案等集中在「设置 → 消息模板」，按类型折叠
- **管理面板**：状态总览、群列表、成员档案、群规审核、词典、记录、日志、设置
- **可观测**：判定记录保存模型、Token、缓存命中、耗时；面板按群汇总今日用量

## 环境要求

| 项目 | 要求 |
| --- | --- |
| AstrBot | **4.24.1 及以上**（插件 Page 最低版本） |
| 推荐 | **4.25.3 及以上**（侧边栏插件入口、主题同步更完整） |
| 群昵称 | **4.30.0 及以上** |
| 平台 | `qq_official` 或 `qq_official_webhook` |
| 依赖 | 无额外 pip 包 |

> 4.24.1 以前无法体验完整面板，**不予推荐**。

## 安装

1. 在 AstrBot 插件市场搜索「QQ官机群管理」安装；
   或把 Release zip 解压到 `data/plugins/astrbot_plugin_qq_group_manager/`。
2. 在 AstrBot 启用 QQ 官方机器人适配器。
3. 群主在 **手机 QQ** 和 **q.qq.com** 两处开启需要的群管理能力（如「移除群成员」）。
4. 打开 AstrBot 面板 → 插件 → **QQ官机群管理**。

> 首次开启「群成员事件」会触发一次 WebSocket 受控重连，机器人可能短暂断连几秒到十几秒，属正常现象；建议避开活跃时段。

## 快速上手

```text
/群管 帮助                     查看完整指令
/群管 禁言 @某人 10分钟 刷屏
/群管 禁言 解除 @某人
/群管 审批 通过 1
/群管 踢人 @某人 理由
/群管 记录 判定 @某人 10
/群管 记录 我的
```

面板入口：

- **插件处理记录**：记录 → 插件处理记录
- **消息模板**：设置 → 消息模板
- **判定与试跑 / 待办**：群规审核 → 判定与试跑

撤销处罚：

```text
/群管 撤销 V12 [理由]
/群管 撤销 #V12 [理由]
```

## 管理面板

| 页面 | 用途 |
| --- | --- |
| 概览 | 运行状态、今日数据、群范围 |
| 群管 | 群列表、当前禁言、入群申请 |
| 成员档案 | 昵称/备注、入群/退群次数 |
| 群规审核 | 群规、举报设置、判定与试跑 |
| 词典 | 内置/自定义词库、白名单、命中测试 |
| 记录 | 判定/禁言/撤回/踢人统一记录 |
| 日志 | 插件运行日志 |
| 设置 | 消息模板、维度和处罚策略 |

## 审核流程

```text
成员引用违规消息 → /群管 举报
        ↓
关键词 / 变体 / 模型 / 群规多维度判断
        ↓
低置信或异常 → 待办；高危 → 撤回/禁言
        ↓
记录进入 /群管 记录，可查详情、撤销、导出
```

- **关键词**：内置/自定义词库、白名单、变体检测
- **模型**：语义判断；模型关闭时只走关键词
- **群规**：按群配置的具体条目和时长
- **变体**：拼音、形近、缩写的确定性兜底，不自动禁言

建议新群先开「试运行」，观察误判率后再关闭。

## 功能边界

- 只支持 QQ 官方机器人；不支持 OneBot / NapCat / Lagrange
- 只记录**本插件执行**的判定、禁言、撤回、踢人；其他管理员在手机 QQ 上的操作无法自动获取
- 「禁言名单」是当前平台状态，可能包含非插件操作的禁言
- 模型判定可能出错；高危内容仍建议人工复核
- 插件不修改 AstrBot 本体，数据保存在本机插件目录

## 常见问题

**面板没有入口 / 显示空白？**  
确认 AstrBot **4.24.1 及以上**，并重载插件；4.25.3 起侧边栏入口更完整。

**为什么看不到别人的撤回/禁言记录？**  
官方没有对应事件，插件只能记录自己执行的操作。

**判定记录没有 Token/用量？**  
旧记录未保存 usage，或当前模型 provider 未返回 usage；新记录才会统计。

**成员昵称不显示？**  
需要 AstrBot **4.30.0 及以上**；更早版本只能显示 QQ 昵称或备注。

**退群次数会被清空吗？**  
不会；次数在 `member_stats.json`，即使开启「退群删档案」也会保留。

## 升级与备份

升级前建议备份：

```text
data/plugin_data/astrbot_plugin_qq_group_manager/
```

重点文件：

- `members.json` / `member_stats.json` / `member_daily_stats.json`
- `mod_verdicts.jsonl`
- `mute_history.json` / `recall_history.json` / `kick_history.json`

首次开启「群成员事件」会触发一次受控重连，机器人可能短暂断连几秒到十几秒，建议避开活跃时段。

## 更多文档

- **[详细手册 docs/GUIDE.md](docs/GUIDE.md)**：配置项、指令边界、审核逻辑、面板操作
- **[CHANGELOG.md](CHANGELOG.md)**：版本变更
- **[SUPPORT.md](SUPPORT.md) / [SECURITY.md](SECURITY.md)**：支持与安全问题

## 数据与隐私

- 数据只存在本机插件目录，不上传第三方服务
- 判定记录、禁言/撤回/踢人记录按群保存在 JSON/JSONL
- 成员档案只保存昵称、备注和次数，不保存聊天原文
- 内置词库来自公开上游，来源与许可证见 [lexicons/THIRD_PARTY_NOTICES.md](lexicons/THIRD_PARTY_NOTICES.md)

## 反馈

- Bug / 功能建议：[GitHub Issues](https://github.com/Canoe16type/astrbot_plugin_qq_group_manager/issues)
- 其他 / 不想公开：`oc16games@outlook.com`
- 匿名满意度问卷：[腾讯文档](https://docs.qq.com/form/page/DWGVkZ3B0WnhubFNX)

反馈时带上：插件版本、AstrBot 版本、平台类型、复现步骤、脱敏日志。

## 许可证

代码 MIT，见 [LICENSE](LICENSE)。  
内置词库按上游许可证分发，完整声明见 [lexicons/THIRD_PARTY_NOTICES.md](lexicons/THIRD_PARTY_NOTICES.md)。

Copyright (c) 2026 Canoe16type
