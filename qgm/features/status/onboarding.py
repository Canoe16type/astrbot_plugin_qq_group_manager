"""首次使用检查：只读，不修改配置。"""

from __future__ import annotations
from ...kernel.storage import DATA_LOCK

import json
import time
from pathlib import Path

from ...kernel import data_health


async def checks(host) -> list[dict]:
    items: list[dict] = []

    groups = list(getattr(host, "_known_groups", {}) or {})
    items.append({
        "key": "group", "label": "机器人已加入群", "ok": bool(groups),
        "detail": f"已记录 {len(groups)} 个群" if groups else "还没有互动过的群",
        "action": "把机器人拉进群，或先在群里 @ 它一次",
    })

    extra_admins = host._read_config_value(("admin", "admin_openids"), default=[], legacy_keys=("admin_openids",)) or []
    astrbot_admins = []
    try:
        astrbot_admins = (host.context.get_config() or {}).get("admins_id") or []
    except Exception:  # noqa: BLE001  # silent-cleanup（读取 AstrBot 管理员失败时仍允许 QQ 群角色）
        pass
    admin_ok = bool(extra_admins or astrbot_admins)
    if admin_ok:
        admin_detail = f"已配置管理员（AstrBot {len(astrbot_admins)} 人 / 插件 {len(extra_admins)} 人）"
    else:
        admin_detail = "未配置 AstrBot 管理员或插件 OpenID；仍可使用 QQ 群角色"
    items.append({
        "key": "admin", "label": "管理员权限可用", "ok": admin_ok,
        "detail": admin_detail,
        "action": "设置 → 管理员填写 OpenID，或直接使用群主/群管理员身份",
    })

    provider_ok = False
    provider_detail = "未找到可用模型 Provider"
    try:
        provider = await host.context.get_using_provider_async()
        provider_ok = provider is not None
        if provider is not None:
            provider_detail = "已找到默认模型 Provider"
    except Exception as e:
        provider_detail = f"读取 Provider 失败: {e}"
    items.append({
        "key": "provider", "label": "审核模型可用", "ok": provider_ok,
        "detail": provider_detail,
        "action": "在 AstrBot 服务商配置中设置默认对话模型",
    })

    try:
        backups = data_health.backup_info(host._plugin_data_dir())
    except Exception:
        backups = []
    items.append({
        "key": "backup", "label": "已有数据备份", "ok": bool(backups),
        "detail": f"已有 {len(backups)} 份备份" if backups else "还没有备份",
        "action": "设置 → 数据备份 → 立即备份",
    })

    try:
        health = data_health.inspect(host._plugin_data_dir())
        bad = list(health.get("errors") or [])
        missing = list(health.get("missing") or [])
        data_ok = not bad
        detail = "数据文件结构正常" if data_ok else f"异常 {len(bad)} 个，缺失 {len(missing)} 个"
    except Exception as e:
        data_ok = False
        detail = f"数据健康检查失败: {e}"
    items.append({
        "key": "data", "label": "数据文件可读", "ok": data_ok,
        "detail": detail,
        "action": "设置 → 数据备份 → 迁移检查，先看报告",
    })

    for i, item in enumerate(items, 1):
        item["step"] = i
    return items


def _state_path(host) -> Path:
    return Path(host._plugin_data_dir()) / "onboarding_state.json"


def is_dismissed(host) -> bool:
    try:
        return bool(json.loads(_state_path(host).read_text(encoding="utf-8")).get("dismissed"))
    except Exception:
        return False


def dismiss(host) -> None:
    with DATA_LOCK:
        path = _state_path(host)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"dismissed": True, "updated_at": int(time.time())}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
