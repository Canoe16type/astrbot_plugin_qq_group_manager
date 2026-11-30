"""数据文件健康检查与手动备份基础。

只做 stat 级检查，避免在低端机器上自检时扫描大 JSONL。
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

FILES = (
    "known_groups.json",
    "members.json",
    "member_stats.json",
    "member_daily_stats.json",
    "mod_verdicts.jsonl",
    "mute_history.json",
    "recall_history.json",
    "kick_history.json",
    "group_intro_state.json",
    "variant_stats.json",
)


def inspect(data_dir: str | Path) -> dict:
    root = Path(data_dir)
    files = []
    for name in FILES:
        p = root / name
        item = {"name": name, "exists": p.exists(), "bytes": 0, "error": ""}
        try:
            if p.exists():
                item["bytes"] = p.stat().st_size
                if name.endswith(".json") and item["bytes"] <= 2_000_000:
                    json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            item["error"] = str(e)[:200]
        files.append(item)
    return {
        "data_dir": str(root),
        "total_bytes": sum(x["bytes"] for x in files),
        "missing": [x["name"] for x in files if not x["exists"]],
        "errors": [x["name"] for x in files if x["error"]],
        "files": files,
    }


def list_backups(data_dir: str | Path, backup_dir: str | Path | None = None) -> list[str]:
    root = Path(data_dir)
    out = Path(backup_dir) if backup_dir else root / "backups"
    if not out.exists():
        return []
    return sorted([p.name for p in out.iterdir() if p.is_dir() and p.name.startswith("qgm-backup-")])


def backup(data_dir: str | Path, backup_dir: str | Path | None = None, keep: int = 10) -> str:
    root = Path(data_dir)
    out = Path(backup_dir) if backup_dir else root / "backups"
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() % 1_000_000:06d}"
    dest = out / f"qgm-backup-{stamp}"
    dest.mkdir(parents=True, exist_ok=False)
    for name in FILES:
        src = root / name
        if src.exists():
            shutil.copy2(src, dest / name)
    keep = max(1, int(keep))
    backups = sorted([p for p in out.iterdir() if p.is_dir() and p.name.startswith("qgm-backup-")], key=lambda p: p.name)
    for old in backups[:-keep]:
        shutil.rmtree(old, ignore_errors=True)
    return str(dest)
