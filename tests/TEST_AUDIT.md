# 测试审计矩阵（2026-12-12）

当前规模：

```text
Python 测试：481 例 / 77 个文件
Node 测试：2 例
```

## 决策分类

### 保留：核心行为测试

这些测试直接验证用户路径，优先保留：

- `test_smart_penalty.py`
- `test_join_approval.py`
- `test_join_request_buttons.py`
- `test_join_welcome.py`
- `test_revoke.py`
- `test_mod_hardening.py`
- `test_mod_image_review.py`
- `test_quote_nested.py`
- `test_records_query.py`
- `test_variant_sync.py`
- `test_lexicon_upload_safety.py`
- `test_data_health.py`
- `test_permissions.py`
- `test_web_acl.py`
- `test_media_url_guard.py`
- `test_prompt_injection.py`
- `tests/js/frontend_numbering.test.mjs`

### 保留：必要契约测试

这些是防止架构回退的“棘轮”，保留但不要当唯一质量门：

- `test_architecture.py`（源码结构契约）
- `test_panel_bundle.py`（分片/体积契约，建议把硬失败改为告警）
- `test_static_hygiene.py`（异常标记契约，需清理非法 noqa）
- `test_template_scope.py`
- `test_backup_contract.py`
- `test_compat_contract.py`
- `test_views_parity.py`
- `test_web_registry.py`

### 更新：源码文本断言改行为断言

优先替换为行为测试：

- `test_log_coverage.py`
- `test_log_context_lint.py`
- `test_panel_html_structure.py`
- `test_no_legacy_alias.py`
- `test_config_single_source.py`

### 删除候选：本轮核对结果

经逐文件比对，**暂无可安全删除项**：

- `test_panel_bundle.py`：脚本顺序/动态代码执行/分片体积，仍唯一
- `test_panel_html_structure.py`：HTML 结构/列数/事件传播，仍唯一
- `test_no_legacy_alias.py`：旧别名回退，仍唯一
- `test_config_single_source.py`：默认项与面板字段一致性，仍唯一
- `test_log_coverage.py` / `test_log_context_lint.py`：日志绑定覆盖，仍唯一

结论：不为了减少数量而删测试；后续只做“源码断言 → 行为断言”的替换。

### 待补：P0 行为

- 审批欢迎语失败（已更新）
- 审批并发（已补）
- 撤销旧禁言遇到新禁言（已补）
- 恢复失败回滚（已补）
- 词库签名变化（已补）
- Web group ACL（已补）
- 图片 URL 私网/scheme（已补）
- 前端分页编号（已补）
- 前端切群竞态（仍缺）
- 备份并发（仍缺）
- 自动通过/轮询覆盖（仍缺）
- 审批 pending 超 20（仍缺）
- `member_role` 引用豁免（仍缺）
- zip bomb/旧备份（仍缺）

## 规则

1. 不再用“源码里有这行”替代用户行为验证。
2. 架构契约测试单独分类，不和行为测试混算覆盖率。
3. 删除测试必须说明被哪个行为测试替代。
4. 每新增一个 P0 修复，至少补一个行为回归测试。
