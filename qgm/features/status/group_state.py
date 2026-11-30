"""群级状态文件：已知群、入群自我介绍状态。

只处理文件格式和容错；业务判断留在 main/features。
"""

from __future__ import annotations

from typing import Any

from ...kernel.storage import read_json, write_json_atomic


def load_known_groups(path: str) -> dict[str, str]:
    data = read_json(path, default={}) or {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items() if isinstance(v, str)}


def save_known_groups(path: str, groups: dict[str, str]) -> None:
    write_json_atomic(path, dict(groups))


def load_intro_state(path: str) -> tuple[dict[str, str], dict[str, float]]:
    data = read_json(path, default={}) or {}
    if not isinstance(data, dict):
        return {}, {}
    done = {str(k): str(v) for k, v in (data.get("done") or {}).items()}
    pending: dict[str, float] = {}
    for k, v in (data.get("pending") or {}).items():
        try:
            pending[str(k)] = float(v)
        except (TypeError, ValueError):
            continue
    return done, pending


def save_intro_state(path: str, done: dict[str, str], pending: dict[str, float]) -> None:
    write_json_atomic(path, {"done": done, "pending": pending})
