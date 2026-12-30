# 2.0 对 Issue #4 的修复与举措

> 对应 Issue：旧版 1.20.2「关闭入群审批与新申请通知后，兜底轮询仍会推送申请通知」

## 问题回顾

旧版 1.20.2 中，把 `approval.enable_approval` 和 `approval.enable_join_request_notify` 设为 `false` 后：

1. `GROUP_JOIN_REQUEST` 事件通道没推送，但兜底轮询 `_poll_group()` 拉到同一批申请后仍直接调用 `_notify_join_requests()` 推群通知；
2. `_notify_join_requests()` 本身不检查通知开关；
3. 自动通过提示 `notify_auto_approved` 只检查自己的开关，不检查 `enable_join_request_notify`；
4. `enable_approval` 当时只用于 Web 面板显示和审批命令判断，不会停止轮询/事件落库，容易堆积待审批记录和日志。

## 2.0 的修复方案

### 1. 通知开关统一出口

- 群内审批通知只由本群 `approval_notify_group` 控制（相当于旧版通知开关的按群升级版）；
- 统一 helper `_approval_notify_enabled(cfg)`：事件路径、轮询路径、自动通过通知全部复用，不再存在绕过路径；
- 轮询在构造按钮/模板和调用发送接口之前检查开关；
- `approval_notify_buttons` 只控制通知里是否携带「通过 / 拒绝」按钮。

### 2. 自动通过通知同样受控

- `msg_join_request_auto_approved` 先检查 `approval_notify_group`，关闭时不发送。

### 3. 双关早退（避免无意义日志和待审批堆积）

- 增加 `_approval_active(gid)`：全局 `enable_approval` 或本群 `approval_notify_group` 任一开启才算审批活跃；
- 两者均为 `false` 时：
  - `GROUP_JOIN_REQUEST` 事件在创建群记录 / 写 `join_requests` / 写日志之前直接 `return`；
  - 轮询在请求 QQ `join_request_list` 之前直接跳过该群；
  - 不再产生无意义日志、审计和待审批记录堆积；
- 同时明确 `enable_approval` 的语义与配置说明，不再只是“展示/命令开关”。

### 4. 轮询配置简化

- 只保留一个全局 `approval_poll_seconds`：
  - `0` = 关闭轮询（只靠事件实时）
  - `>0` = 按秒轮询（最小 1 秒，默认 60 秒，建议 30~60 秒）
- 移除 `approval_join_event_mode`、`approval_poll_interval_fallback`；
- 调度循环 tick 调整为 1 秒，支持短间隔测试；
- 增加 `join_requests.notified` 状态追踪：
  - 新申请重置 `notified=0`；
  - 发送成功才标记为 1；
  - 发送失败/历史 pending 会在后续轮询重试，避免永远卡住不发。

### 5. 顺藤摸瓜修复的生命周期问题

- 旧版停用/关闭后，之前挂上的 botpy 钩子、后台任务、事件监听可能残留，出现“插件关了还在工作”；
- 2.0 停用/卸载/重载时：
  - 设置 `_unloaded=True`；
  - 取消日报、清理、事件钩子重试等全部后台任务；
  - 还原 parser / client handler；
  - 日志/审计 SSE 输出 `:bye` 并结束；
- 未启用本插件的实例不注入任何 botpy 钩子；白名单运行中关闭后事件会被立即拦截；
- 钩子采用链式调用，不覆盖其他插件（包括旧版 1.x）的回调。

## 验证与回归

- 单元测试覆盖：审批通知门控、双关早退、轮询 notified 重试、生命周期卸载清理；
- 真实 QQ 官方机器人实例多次测试：关闭本群审批通知后轮询/事件/自动通过均不发送群通知；双关后不再请求 `join_request_list`、不再堆积待办；
- 在发布版本以前多次理论、实际测试中未监测到异常行为；若后续未被报告同类问题，则判定此问题修复完毕。

## 配置对照（1.20.2 → 2.0）

| 旧版（1.20.2） | 2.0 |
|---|---|
| `approval.enable_approval`（全局） | `enable_approval`（全局，启用入群审批功能/指令） |
| `approval.enable_join_request_notify`（全局） | `approval_notify_group`（按群，群内审批通知） |
| 轮询间隔/兜底多开关 | `approval_poll_seconds`（0=关闭，>0=间隔秒） |
| 按钮开关 | `approval_notify_buttons`（只控制是否带按钮） |

## 说明

- 关闭通知只影响群消息，不影响申请接收/落库/待办和手动审批；
- 若希望完全静默，除 `approval_notify_group=false` 外，确认审批日报 `approval_report_enabled=false`；
- 旧版 1.20.2 不发布单独补丁，后续修复集中在 2.0。
