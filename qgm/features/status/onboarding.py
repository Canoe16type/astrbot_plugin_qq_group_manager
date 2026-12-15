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
    platforms = host._platform_list() if hasattr(host, "_platform_list") else []
    names = []
    for x in platforms:
        if isinstance(x, dict):
            label = str(x.get("name") or "").strip()
            pid = str(x.get("id") or "").strip()
            names.append(f"{label or pid}({pid[-6:]})" if pid else (label or "未命名实例"))
        else:
            names.append(str(x))
    items.append({
        "key": "platform", "label": "QQ 官机适配器", "ok": bool(platforms), "required": True,
        "detail": ("已发现：" + "、".join(names[:6])) if platforms else "未发现 qq_official / qq_official_webhook",
        "action": "在 AstrBot 平台配置中添加 QQ 官方机器人", "tab": "settings",
    })
    # 只读本地已知群，不查询群信息，避免新手引导被远端接口拖住。
    group_names = [str(g)[-6:] for g in list(groups)[:6]]
    items.append({
        "key": "group", "label": "机器人已加入群", "ok": bool(groups), "required": True,
        "detail": ("已记录：" + "、".join(group_names)) if groups else "还没有互动过的群",
        "action": "把机器人拉进群，或先在群里 @ 它一次", "tab": "ops",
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
        "key": "admin", "label": "管理员权限可用", "ok": admin_ok, "required": True,
        "detail": admin_detail,
        "action": "设置 → 管理员填写 OpenID，或直接使用群主/群管理员身份", "tab": "settings",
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
        "key": "provider", "label": "审核模型可用", "ok": provider_ok, "required": True,
        "detail": provider_detail,
        "action": "在 AstrBot 服务商配置中设置默认对话模型", "tab": "settings",
    })

    try:
        backups = data_health.backup_info(host._plugin_data_dir())
    except Exception:
        backups = []
    items.append({
        "key": "backup", "label": "已有数据备份（建议）", "ok": bool(backups), "required": False,
        "detail": f"已有 {len(backups)} 份备份" if backups else "还没有备份，建议先建一份",
        "action": "设置 → 数据备份 → 立即备份", "tab": "settings",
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
        "key": "data", "label": "数据文件可读", "ok": data_ok, "required": True,
        "detail": detail,
        "action": "设置 → 数据备份 → 迁移检查，先看报告", "tab": "settings",
    })

    for i, item in enumerate(items, 1):
        item["step"] = i
    return items


def _state_path(host) -> Path:
    return Path(host._plugin_data_dir()) / "onboarding_state.json"


def state(host) -> dict:
    try:
        return json.loads(_state_path(host).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001  # silent-cleanup
        return {}


def is_dismissed(host) -> bool:
    return bool(state(host).get("dismissed"))


def dismiss(host, completed: bool = False) -> None:
    try: host.logger.info(f"[新手引导] action={'complete' if completed else 'later'}")
    except Exception:  # noqa: BLE001  # silent-cleanup
        pass
    with DATA_LOCK:
        path = _state_path(host)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"dismissed": True, "completed": bool(completed), "updated_at": int(time.time())}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)


def reset(host) -> None:
    try: host.logger.info("[新手引导] action=reopen")
    except Exception:  # noqa: BLE001  # silent-cleanup
        pass
    with DATA_LOCK:
        path = _state_path(host)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"dismissed": False, "completed": False, "updated_at": int(time.time())}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
