# 技术债与待验证清单

> 仅记录，不代表已排期。按风险/收益排序。

## 已验证，值得修

### P1 正则扫描仍在事件循环同步执行

`qgm/features/lexicon/lexicon.py` 的规则扫描使用同步 `re.search`，长文本或复杂规则可能卡住事件循环。  
已拒绝嵌套量词，但不能覆盖所有灾难性回溯模式。

方向：

- 扫描放入 `asyncio.to_thread` + `wait_for(1s)`
- 高危规则在保存时直接拒绝，而不是只 warning
- 保留现有 4000 字符截断

### P1 pages/views 双份前端源码

`pages/dashboard` 与 `views/qq_group_manager` 现在是完整复制，靠 `test_views_parity` 防漂移。  
可行，但改页面时容易漏跑测试。

方向：

- CI 构建时从单一源生成另一份
- 或提交前自动 sync 脚本
- 保留双目录兼容 4.29 / 4.30

### P2 缺少 dev 依赖与 lint

当前没有 `requirements-dev.txt`，lint 主要靠 pyflakes。  
方向：

- 增加 `ruff` 最小规则集
- CI 固定 dev 依赖
- 先只查未定义名/未使用导入/明显错误，不一次性全库格式化

### P2 变体 shadow 统计没有面板汇总

shadow 模式的数据已进入 `variant_stats` / 日志，但面板缺少集中视图。  
方向：

- 设置页或审核页增加 shadow 命中/误判率统计
- 不改变 shadow 只记录不处罚的语义

### P2 `risk_of()` 只提示不拦截

高风险正则目前是 warning，普通群管可能不会读警告。  
方向：

- 高危规则保存时二次确认
- 或默认拒绝保存，允许显式高级选项覆盖

## 待复核

### `ci.yml` 的 `branches: ain]`

公开 `main @ cc96328` 重新 clone 后是：

```yaml
on:
  push:
    branches: [main]
```

当前无法复现 `ain]`。可能是另一个分支/提交或旧 clone；在拿到具体 commit 前保持“待复核”，不直接判误报。

### 根目录 shim 注释与兜底行为不一致（P3）

`plugin_logger.py` 的 `except ImportError` 注释原写“测试脚本把插件目录直接加进 sys.path”，但 `qgm/integrations/plugin_logger.py` 顶层依赖 `from astrbot.api import logger`。  
无 astrbot 环境下按该路径加载仍会 `ModuleNotFoundError`。

处理：

- 已把注释改为“非包加载（插件目录在 sys.path）；仍需 astrbot 已安装”
- 或后续改成延迟获取 logger，让无 astrbot 环境也能导入（低优先级）
