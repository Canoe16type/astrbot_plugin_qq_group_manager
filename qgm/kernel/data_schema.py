"""数据目录 schema manifest。"""

from __future__ import annotations
from .storage import DATA_LOCK

import json
import time
from pathlib import Path

SCHEMA_VERSION = 1
MANIFEST = "data_manifest.json"


def read_plugin_version() -> str:
    """从插件 metadata.yaml 读取当前版本；不依赖 AstrBot 实例属性。"""
    path = Path(__file__).resolve().parents[2] / "metadata.yaml"
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("version:"):
                return line.split(":", 1)[1].strip().strip('"\'')
    except Exception:  # noqa: BLE001  # silent-cleanup（读不到 metadata 时由 AstrBot 版本缺省处理）
        pass
    return ""


def read(data_dir: str | Path) -> dict:
    p = Path(data_dir) / MANIFEST
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def ensure(data_dir: str | Path, plugin_version: str = "", logger=None) -> dict:
    root = Path(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    now = int(time.time())
    data = read(root)
    old_version = str(data.get("plugin_version") or "") if data else ""
    new_version = str(plugin_version or read_plugin_version())
    if data and old_version and new_version and old_version != new_version:
        try:
            from . import data_health
            data_health.backup(root, kind="auto", reason=f"upgrade-{old_version}-to-{new_version}", logger=logger)
        except Exception:  # noqa: BLE001  # silent-cleanup（升级备份失败不阻断启动）
            pass
    if not data:
        data = {"schema": SCHEMA_VERSION, "created_at": now}
    data["schema"] = SCHEMA_VERSION
    data["updated_at"] = now
    if new_version:
        data["plugin_version"] = new_version
    with DATA_LOCK:
        p = root / MANIFEST
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)
    return data
