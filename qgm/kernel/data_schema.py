"""数据目录 schema manifest。"""

from __future__ import annotations

import json
import time
from pathlib import Path

SCHEMA_VERSION = 1
MANIFEST = "data_manifest.json"


def read(data_dir: str | Path) -> dict:
    p = Path(data_dir) / MANIFEST
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def ensure(data_dir: str | Path, plugin_version: str = "") -> dict:
    root = Path(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    now = int(time.time())
    data = read(root)
    old_version = str(data.get("plugin_version") or "") if data else ""
    new_version = str(plugin_version or "")
    if data and old_version and new_version and old_version != new_version:
        try:
            from . import data_health
            data_health.backup(root, kind="auto", reason=f"upgrade-{old_version}-to-{new_version}")
        except Exception:  # noqa: silent-cleanup（升级备份失败不阻断启动）
            pass
    if not data:
        data = {"schema": SCHEMA_VERSION, "created_at": now}
    data["schema"] = SCHEMA_VERSION
    data["updated_at"] = now
    if plugin_version:
        data["plugin_version"] = str(plugin_version)
    p = root / MANIFEST
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)
    return data
