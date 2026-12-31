"""Per-group moderation rules."""
from __future__ import annotations


class RulesService:
    """类 RulesService：rules 模块的数据/业务对象。"""
    def __init__(self, store):
        self.store = store

    def list(self, group_id: str, enabled_only: bool = True):
        return self.store.list_rules(group_id, enabled_only)

    def add(self, group_id: str, content: str, severity: str = "normal", mute_minutes: int = 0):
        return self.store.add_rule(group_id, content, severity, mute_minutes)

    def update(self, group_id: str, rule_id: int, **fields) -> bool:
        return self.store.update_rule(group_id, rule_id, **fields)

    def delete(self, group_id: str, rule_id: int) -> bool:
        return self.store.delete_rule(group_id, rule_id)

    def clear(self, group_id: str) -> int:
        return self.store.clear_rules(group_id)

    def prompt_text(self, group_id: str) -> str:
        return chr(10).join(f"- {r['content']}" for r in self.list(group_id)[:50])
