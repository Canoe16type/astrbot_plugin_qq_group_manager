# 贡献指南

欢迎提交 Issue 与 PR。

## 提交前

- 先搜索已有 Issue，确认不是重复问题
- 使用 `.github/ISSUE_TEMPLATE` 里的模板
- 日志请脱敏，删除 AppID / AppSecret / openid / 群名 / 成员昵称
- Bug 请附：插件版本、AstrBot 版本、平台、复现步骤、期望与实际结果

## PR

- 保持模块边界：业务逻辑放 `qgm2/core` / `qgm2/app`，Web 适配放 `qgm2/interfaces/astrbot`，前端放 `views/qgm2`
- 新功能请补单元测试；不要破坏 17 页 Plugin Page 沙箱限制
- 提交说明写清楚改动原因与影响范围
