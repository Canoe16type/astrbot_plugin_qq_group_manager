# 技术债与待验证清单

## 已完成（1.16.3）

- 正则命中增加 1s 超时，超时返回空并记 WARNING
- 自定义正则保存改用 `risk_of`，高危规则直接拒绝
- `views` 由 `pages/dashboard` 单一源生成/校验：`tools/sync_views.py` + CI
- 增加 `requirements-dev.txt` 与 `ruff` 最小规则（F821/F822/F823）
- shadow 统计面板核对：审核页已按通道展示 scan/hit/shadow/recall，无需新增

> 仅记录，不代表已排期。按风险/收益排序。

## 已验证，值得修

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
