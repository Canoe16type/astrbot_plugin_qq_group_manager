"""成员事件按群偏好：目前只控制多次进/退群专用文案。"""

from __future__ import annotations
from ...kernel.storage import DATA_LOCK

import json
from pathlib import Path


def _path(host) -> Path:
    return Path(host._plugin_data_dir()) / "member_group_prefs.json"


def _load(host) -> dict:
    try:
        data = json.loads(_path(host).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001  # silent-cleanup（文件缺失/损坏按默认值）
        return {}


def _save(host, data: dict) -> None:
    with DATA_LOCK:
        p = _path(host)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)


def rejoin_copy(host, group: str) -> bool:
    """默认开启，保持旧行为；群可显式关闭。"""
    item = _load(host).get(str(group or "")) or {}
    return bool(item.get("rejoin_copy", True))


def set_rejoin_copy(host, group: str, enabled: bool) -> None:
    data = _load(host)
    item = data.setdefault(str(group or ""), {})
    item["rejoin_copy"] = bool(enabled)
    _save(host, data)
