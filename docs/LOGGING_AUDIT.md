# 日志覆盖审计

| 组件 | 成功/状态 | 跳过/降级 | 失败 |
| --- | --- | --- | --- |
| 群生命周期 | 入群、退群、介绍发送 INFO | 配置关闭/无文案 INFO | 接口失败 WARNING |
| 审核 | 判定、规则命中、模型调用 INFO | 试跑/豁免/证据不足 DEBUG/INFO | 解析失败、接口失败 WARNING |
| 处罚 | 禁言、撤回、踢人、撤销 INFO | 重复/目标无效 DEBUG | 接口失败 WARNING/ERROR |
| 审批 | 事件/轮询、通过/拒绝、日报 INFO | 无申请/权限不足 DEBUG/INFO | 拉取/发送失败 WARNING |
| 成员事件 | 入群、退群、档案更新 INFO | 非 QQ 官方/结构不匹配 DEBUG/WARNING | 注入/处理异常 WARNING/ERROR |
| 词库/变体 | 加载、命中 INFO | 无命中/白名单 DEBUG | 上游/正则失败 WARNING |
| 模板/发送 | 发送成功 DEBUG/INFO | markdown 降级、图片缺失 WARNING/INFO | 发送失败 ERROR |
| 数据/备份 | 创建、恢复、迁移 INFO | 空备份/容量限制 INFO | 损坏、恢复失败 ERROR |
| Web/命令 | 请求完成 DEBUG、清理操作 INFO | 权限不足/空结果 DEBUG/INFO | 参数/内部异常 WARNING/ERROR |
| 兼容 | 探针通过 INFO | 能力降级 WARNING | 探针执行失败 WARNING |
| 新手检查 | 检查完成 INFO | 未配置项 WARNING | 执行失败 WARNING |

## 约定

- `[组件][动作] key=value`
- 预期跳过不用 WARNING
- 可恢复失败 WARNING，影响数据/核心链路 ERROR
- OpenID 只显示前 6 后 4
- 原文只在 DEBUG 截断显示
- 同一降级不重复刷屏

## 边界

`host.logger` 统一指向 `astrbot.api.logger`；`LogBuffer` 只作为 Handler 挂载，不替代官方 logger。

旧模块中仍有历史格式日志，但都带组件前缀，可按组件搜索；新增和关键链路统一走 `qgm/kernel/observability.py`。
