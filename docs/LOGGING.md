# 日志规范

统一格式：

```text
[组件][动作] key=value key=value
```

## 级别

| 级别 | 用途 |
| --- | --- |
| ERROR | 数据损坏/丢失、核心链路不可用、需要用户处理 |
| WARNING | 可恢复但需要关注：重试后失败、模型解析失败、适配器降级 |
| INFO | 生命周期、备份、审批、处罚、降级策略等状态变化 |
| DEBUG | 正常流程细节、缓存命中、预期跳过、脱敏预览 |

## 禁止

- 不打印 token、cookie、完整 OpenID、完整消息原文
- 预期跳过不要用 WARNING
- 不重复刷同一条降级日志
- 不把模型思维链当日志

## 常用字段

```text
group=... openid=前6…后4 result=ok reason=... elapsed=12.3ms
```

组件级覆盖矩阵见 `docs/LOGGING_AUDIT.md`。
