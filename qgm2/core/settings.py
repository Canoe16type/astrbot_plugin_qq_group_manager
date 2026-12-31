"""Validation schemas for global and group settings."""
from __future__ import annotations

from .categories import DEFAULT_COMMON_BAN

GROUP_SCHEMA = {
    "audit_enabled": ("bool", None),
    "enable_keyword": ("bool", None),
    "enable_model": ("bool", None),
    "enable_vision": ("bool", None),
    "enable_file_text": ("bool", None),
    "enable_voice_text": ("bool", None),
    "dry_run": ("bool", None),
    "store_normal_verdicts": ("bool", None),
    "moderation_action": ("enum", {"notice", "recall", "mute", "recall_mute"}),
    "mute_minutes": ("int", (1, 43200)),
    "keywords": ("str_list", None),
    "variant_enabled": ("bool", None),
    "variant_confusable": ("bool", None),
    "variant_abbr": ("bool", None),
    "variant_fuzzy": ("bool", None),
    "variant_min_chars": ("int", (2, 12)),
    "enabled_lexicons": ("str_list", None),
    "whitelist": ("str_list", None),
    "context_size": ("int", (0, 50)),
    "report_enabled": ("bool", None),
    "report_daily_enabled": ("bool", None),
    "report_time": ("str", (0, 20)),
    "report_group": ("str", (0, 80)),
    "report_daily_limit": ("int", (0, 1000)),
    "report_limit_per_hour": ("int", (0, 1000)),
    "report_cooldown_seconds": ("int", (0, 3600)),
    "report_manual_review": ("bool", None),
    "report_notify_admins": ("bool", None),
    "report_allow_appeal": ("bool", None),
    "report_ack_enabled": ("bool", None),
    "reply_when_clean": ("bool", None),
    "audit_auto_action": ("bool", None),
    "member_registry_enabled": ("bool", None),
    "member_record_on_message": ("bool", None),
    "member_leave_notify": ("bool", None),
    "member_remove_notify": ("bool", None),
    "evidence_enabled": ("bool", None),
    "voice_max_seconds": ("int", (1, 600)),
    "file_max_mb": ("int", (1, 50)),
    "approval_notify_group": ("bool", None),
    "approval_notify_buttons": ("bool", None),
    "approval_button_permission": ("enum", {"admin", "everyone"}),
    "approval_button_max_requests": ("int", (1, 5)),
    "approval_report_enabled": ("bool", None),
    "approval_report_time": ("str", (0, 20)),
    "approval_report_group": ("str", (0, 80)),
    "appeal_enabled": ("bool", None),
    "appeal_allow_mute": ("bool", None),
    "appeal_allow_recall": ("bool", None),
    "appeal_max_per_day": ("int", (1, 100)),
    "welcome_enabled": ("bool", None),
    "rejoin_copy": ("bool", None),
    "rejoin_notify": ("bool", None),
}

# 插件内部使用的 settings key，不对应全局配置项，自检/清理必须保留
INTERNAL_SETTING_KEYS = {"migration_v1_done"}

GLOBAL_SCHEMA = {
    "log_level": ("enum", {"DEBUG", "INFO", "WARN", "ERROR"}),
    "log_concise": ("bool", None),
    "default_model": ("str", (0, 120)),
    "model_timeout_seconds": ("int", (1, 120)),
    "model_max_retries": ("int", (0, 5)),
    "model_cache_enabled": ("bool", None),
    "model_cache_ttl_hours": ("int", (1, 8760)),
    "model_cache_max_rows": ("int", (50, 100000)),
    "model_cache_min_confidence": ("float", (0.0, 1.0)),
    "model_cache_include_context": ("bool", None),
    "vision_model": ("str", (0, 120)),
    "fallback_model": ("str", (0, 120)),
    "stt_provider_id": ("str", (0, 120)),
    "log_retention_days": ("int", (1, 365)),
    "backup_retention_days": ("int", (1, 365)),
    "backup_max_count": ("int", (1, 500)),
    "storage_max_mb": ("int", (0, 20480)),
    "verdict_retention_days": ("int", (1, 365)),
    "audit_retention_days": ("int", (1, 730)),
    "cleanup_interval_seconds": ("int", (30, 86400 * 7)),
    "auto_backup": ("bool", None),
    "approval_poll_seconds": ("int", (0, 3600)),
    "common_ban": ("str", (0, 8000)),
    "smart_penalty": ("bool", None),
    "smart_tier_bump_at": ("int", (0, 100)),
    "smart_force_mute_priors": ("int", (0, 100)),
    "smart_max_multiplier": ("int", (1, 10)),
    "confidence_threshold": ("float", (0.0, 1.0)),
    "warn_confidence_threshold": ("float", (0.0, 1.0)),
    "max_mute_seconds": ("int", (60, 2592000)),
        "enable_test_mode": ("bool", None),
    "admin_use_astrbot_admin": ("bool", None),
    "admin_use_qq_role": ("bool", None),
    "admin_mode": ("enum", {"any", "all"}),
    "admin_openids": ("str_list", None),
    "target_group_openids": ("str_list", None),
    "enable_mute": ("bool", None),
    "enable_recall": ("bool", None),
    "enable_approval": ("bool", None),
    "default_mute_reason": ("str", (0, 120)),
    "default_mute_seconds": ("int", (1, 2592000)),
    "recall_history_max_per_group": ("int", (0, 100000)),
    "enable_qq_event_hooks": ("bool", None),
    "enable_new_group_welcome": ("bool", None),
    "enable_group_add_intro": ("bool", None),
    "enable_group_del_purge": ("bool", None),
    "log_to_file": ("bool", None),
    "verdict_max_records": ("int", (0, 100000)),
    "image_keep_days": ("int", (1, 365)),
    "image_max_mb": ("int", (1, 50)),
    "image_quota_mb": ("int", (10, 4096)),
    "log_max_entries": ("int", (100, 20000)),
    "lexicon_upstream_url": ("str", (0, 300)),
    "lexicon_upstream_mirror": ("str", (0, 300)),
    "lexicon_upstream_force_mirror": ("bool", None),
    "lexicon_upstream_auto_enable": ("bool", None),
    "lexicon_upstream_update_hours": ("int", (0, 720)),
}


def _validate(schema: dict, data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("settings must be object")
    out = {}
    for key, value in data.items():
        if key not in schema:
            raise ValueError(f"unknown setting: {key}")
        kind, rule = schema[key]
        if kind == "bool":
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be bool")
        elif kind == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{key} must be int")
            lo, hi = rule
            if value < lo or value > hi:
                raise ValueError(f"{key} out of range")
        elif kind == "float":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{key} must be number")
            lo, hi = rule
            if float(value) < lo or float(value) > hi:
                raise ValueError(f"{key} out of range")
            value = float(value)
        elif kind == "str":
            if not isinstance(value, str) or len(value) > rule[1]:
                raise ValueError(f"{key} must be short string")
        elif kind == "enum":
            if not isinstance(value, str) or value not in rule:
                raise ValueError(f"{key} invalid value")
        elif kind == "str_list":
            if not isinstance(value, list) or any(not isinstance(x, str) or len(x) > 100 for x in value):
                raise ValueError(f"{key} must be list of short strings")
            if len(value) > 500:
                raise ValueError(f"{key} too many items")
        out[key] = value
    return out


def validate_group_settings(data: dict) -> dict:
    return _validate(GROUP_SCHEMA, data)


def validate_global_settings(data: dict) -> dict:
    return _validate(GLOBAL_SCHEMA, data)


GROUP_DEFAULTS = {
    "audit_enabled": False,
    "enable_keyword": True,
    "enable_model": False,
    "enable_vision": False,
    "enable_file_text": False,
    "enable_voice_text": False,
    "dry_run": True,
    "store_normal_verdicts": False,
    "moderation_action": "notice",
    "mute_minutes": 10,
    "keywords": [],
    "variant_enabled": False,
    "variant_confusable": True,
    "variant_abbr": True,
    "variant_fuzzy": False,
    "variant_min_chars": 3,
    "enabled_lexicons": [],
    "whitelist": [],
    "context_size": 6,
    "report_enabled": True,
    "report_daily_enabled": False,
    "report_time": "",
    "report_group": "",
    "report_daily_limit": 0,
    "report_limit_per_hour": 0,
    "report_cooldown_seconds": 0,
    "report_manual_review": False,
    "report_notify_admins": False,
    "report_allow_appeal": True,
    "report_ack_enabled": True,
    "reply_when_clean": True,
    "audit_auto_action": False,
    "member_registry_enabled": True,
    "member_record_on_message": True,
    "member_leave_notify": False,
    "member_remove_notify": False,
    "evidence_enabled": True,
    "voice_max_seconds": 60,
    "file_max_mb": 5,
    "approval_notify_group": False,
    "approval_notify_buttons": True,
    "approval_button_permission": "admin",
    "approval_button_max_requests": 3,
    "approval_report_enabled": False,
    "approval_report_time": "",
    "approval_report_group": "",
    "appeal_enabled": False,
    "appeal_allow_mute": True,
    "appeal_allow_recall": True,
    "appeal_max_per_day": 5,
    "welcome_enabled": False,
    "rejoin_copy": True,
    "rejoin_notify": False,
}
