# QQ官机群管理

> **QQ 官方机器人专用群管插件：举报审核 + Web 管理面板。**  
> 把群规、举报、处罚、入群审批、成员档案和操作记录收进一个插件、一套记录、一个面板。

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![version](https://img.shields.io/badge/version-1.10.0-blue.svg)](CHANGELOG.md)
[![AstrBot](https://img.shields.io/badge/AstrBot-4.24.1%20~%204.x-6f42c1.svg)](#环境要求)
[![platform](https://img.shields.io/badge/platform-qq__official-1f72c4.svg)](#环境要求)

> 🤖 **AI 辅助声明**：本插件的代码与文档由 AI 辅助生成，经人工审核与实测后发布。  
> 如有与描述不符的表现，请按下方[反馈](#反馈)告知。

## 能做什么

- **举报审核**：引用消息发 `/群管 举报`，按关键词、变体、模型、群规判断并处置
- **禁言 / 撤回 / 踢人**：多时长禁言、解除、名单；引用撤回或按 ID 撤回；踢人留档
- **入群审批**：申请推到群里，带「通过 / 拒绝」按钮；也可用 `/群管 审批`
- **成员档案**：保存 `openid ↔ 昵称/备注`，统计入群/退群次数
- **统一记录**：查判定/禁言/撤回/踢人；普通成员可查自己的记录
- **消息模板**：审核、欢迎、退群、审批话术统一在「设置 → 消息模板」
- **词库与变体**：内置/自定义词库、白名单、命中测试；变体只做关键词兜底
- **Web 面板**：状态、群规、词典、记录、日志、设置集中管理

审核链路：

```text
引用消息 → /群管 举报 → 关键词/变体/模型/群规 → 待办或处罚 → 记录 → 可撤销
```

## 环境要求

| 项目 | 要求 |
| --- | --- |
| AstrBot | **4.24.1 及以上**（插件 Page 最低版本） |
| 推荐 | **4.25.3 及以上**（侧边栏入口、主题同步） |
| 群昵称 | **4.30.0 及以上** |
| 平台 | `qq_official` / `qq_official_webhook` |
| 依赖 | 无额外 pip 包 |

## 安装

1. AstrBot 插件市场搜索「QQ官机群管理」安装；或把 Release zip 解压到 `data/plugins/astrbot_plugin_qq_group_manager/`
2. 启用 QQ 官方机器人适配器
3. 群主在 **手机 QQ** 和 **q.qq.com** 开启需要的群管理能力
4. 面板 → 插件 → **QQ官机群管理**

> 首次开启「群成员事件」会触发一次受控重连，可能短暂断连几秒到十几秒。

## 快速上手

```text
/群管 帮助
/群管 举报                  # 先引用违规消息
/群管 禁言 @某人 10分钟 刷屏
/群管 审批 通过 1
/群管 踢人 @某人 理由
/群管 记录 判定 @某人 10
/群管 记录 我的
```

撤销：

```text
/群管 撤销 V12 [理由]
/群管 撤销 @某人 [理由]      # 撤销最近一次
```

## 面板

```text
概览 / 群管 / 成员档案 / 群规审核 / 词典 / 记录 / 日志 / 设置
```

- 记录：判定 / 禁言 / 撤回 / 踢人统一列表
- 群规审核：群规、举报设置、判定与试跑
- 设置：消息模板、审核维度、处罚策略

## 定位与边界

- 只支持 QQ 官方机器人；不支持 OneBot / NapCat / Lagrange / go-cqhttp
- 只记录**本插件执行**的操作；其他管理员在手机 QQ 上的撤回/禁言无法自动获取
- 只做 QQ 官机群管，不含非群管模块；不改 AstrBot 本体，零额外依赖
- 默认建议先开「试运行」，观察误判率后再关闭

## 数据与隐私

- 数据只存在本机插件目录，不上传第三方
- 判定、禁言、撤回、踢人记录按群保存
- 成员档案只保存昵称、备注和次数，不保存聊天原文
- 词库来源与许可证见 [lexicons/THIRD_PARTY_NOTICES.md](lexicons/THIRD_PARTY_NOTICES.md)

## 更多文档

- **[详细手册 docs/GUIDE.md](docs/GUIDE.md)**
- **[CHANGELOG.md](CHANGELOG.md)**
- **[SUPPORT.md](SUPPORT.md) / [SECURITY.md](SECURITY.md)**

## 反馈

- Bug / 建议：[GitHub Issues](https://github.com/Canoe16type/astrbot_plugin_qq_group_manager/issues)
- 其他 / 不想公开：`oc16games@outlook.com`
- 匿名问卷：[腾讯文档](https://docs.qq.com/form/page/DWGVkZ3B0WnhubFNX)

## 许可证

代码 MIT，见 [LICENSE](LICENSE)。  
内置词库按上游许可证分发，完整声明见 [lexicons/THIRD_PARTY_NOTICES.md](lexicons/THIRD_PARTY_NOTICES.md)。
