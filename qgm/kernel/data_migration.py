"""旧数据只读迁移检查。"""

from __future__ import annotations

import json
from pathlib import Path

from .data_health import FILES
from . import data_schema


def _check_json(p: Path, name: str, issues: list[str]) -> None:
    if not p.exists():
        issues.append(f"缺少 {name}")
        return
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        issues.append(f"{name} JSON 解析失败：{e}")
        return
    if not isinstance(data, dict):
        issues.append(f"{name} 顶层不是对象")
        return
    if name in ("mute_history.json", "recall_history.json"):
        if "records" not in data or not isinstance(data.get("records"), dict):
            issues.append(f"{name} 不是 {{seq, records}} 结构")
    if name == "known_groups.json" and "records" in data:
        issues.append("known_groups.json 疑似旧包装格式")


def _check_jsonl(p: Path, name: str, issues: list[str], limit: int = 20000) -> None:
    if not p.exists():
        issues.append(f"缺少 {name}")
        return
    bad = 0
    for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines()):
        if i >= limit:
            break
        if not line.strip():
            continue
        try:
            json.loads(line)
        except Exception:
            bad += 1
    if bad:
        issues.append(f"{name} 有 {bad} 行无法解析")


def report(data_dir: str | Path) -> dict:
    root = Path(data_dir)
    issues: list[str] = []
    manifest = data_schema.read(root)
    for name in FILES:
        p = root / name
        if name.endswith(".jsonl"):
            _check_jsonl(p, name, issues)
        else:
            _check_json(p, name, issues)
    errors = [x for x in issues if "解析失败" in x or "不是" in x]
    return {
        "status": "error" if errors else ("warn" if issues else "ok"),
        "schema": manifest.get("schema", 0),
        "plugin_version": manifest.get("plugin_version", ""),
        "missing": [x for x in issues if x.startswith("缺少")],
        "issues": issues,
        "files": len(FILES),
    }
