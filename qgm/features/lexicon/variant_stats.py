"""变体通道统计（按群 JSON 持久化）。

只统计数量，不保存命中词、消息原文或用户内容：
- scan: 本群进入变体扫描的次数
- hit: 某通道产生疑似命中
- shadow: 命中后按 shadow 仅记录
- recall: 实际撤回成功
- recall_failed: 撤回失败/无消息 ID
"""

from __future__ import annotations

import time
from pathlib import Path

from ...kernel import storage

FILE = "variant_stats.json"
CHANNELS = ("pinyin", "confusable", "abbr", "fuzzy", "literal")


def _path(host) -> Path:
    return Path(host._plugin_data_dir()) / FILE


def _load(host) -> dict:
    data = storage.read_json(str(_path(host)), default={}) or {}
    if not isinstance(data, dict):
        return {"version": 1, "groups": {}}
    data.setdefault("version", 1)
    data.setdefault("groups", {})
    return data


def bump(host, group: str, channel: str, key: str) -> None:
    """记录一次事件；写失败不影响审核主流程。"""
    if not group:
        return
    try:
        data = _load(host)
        g = data["groups"].setdefault(str(group), {
            "scans": 0, "hits": 0, "shadow": 0, "recall": 0, "recall_failed": 0,
            "channels": {}, "updated_at": 0,
        })
        if key == "scan":
            g["scans"] = int(g.get("scans") or 0) + 1
        elif key == "hit":
            g["hits"] = int(g.get("hits") or 0) + 1
        elif key in ("shadow", "recall", "recall_failed"):
            g[key] = int(g.get(key) or 0) + 1
        ch = str(channel or "unknown")
        if key in ("hit", "shadow", "recall", "recall_failed"):
            c = g["channels"].setdefault(ch, {"hits": 0, "shadow": 0, "recall": 0, "recall_failed": 0})
            ck = "hits" if key == "hit" else key
            c[ck] = int(c.get(ck) or 0) + 1
        g["updated_at"] = int(time.time())
        storage.write_json_atomic(str(_path(host)), data)
    except Exception:
        return


def _resolve_group(groups: dict, group: str) -> str:
    """面板可能传短群号，存储里通常是完整 openid；按后缀兼容。"""
    target = str(group or "")
    if not target:
        return ""
    if target in groups:
        return target
    for key in groups:
        if str(key).endswith(target) or target.endswith(str(key)):
            return str(key)
    return target


def clear(host, group: str = "") -> None:
    """清空指定群或全部群的变体统计；清空判定记录时同步调用。"""
    try:
        data = _load(host)
        if group:
            data["groups"].pop(_resolve_group(data["groups"], group), None)
        else:
            data["groups"] = {}
        storage.write_json_atomic(str(_path(host)), data)
    except Exception:
        return


def summary(host, group: str = "") -> dict:
    data = _load(host)
    groups = data.get("groups") or {}
    if group:
        g = groups.get(_resolve_group(groups, group)) or {}
        rows = g.get("channels") or {}
    else:
        agg = {"scans": 0, "hits": 0, "shadow": 0, "recall": 0, "recall_failed": 0, "channels": {}}
        for g in groups.values():
            for k in ("scans", "hits", "shadow", "recall", "recall_failed"):
                agg[k] += int(g.get(k) or 0)
            for ch, c in (g.get("channels") or {}).items():
                a = agg["channels"].setdefault(ch, {"hits": 0, "shadow": 0, "recall": 0, "recall_failed": 0})
                for k in ("hits", "shadow", "recall", "recall_failed"):
                    a[k] += int(c.get(k) or 0)
        g = agg
        rows = agg["channels"]
    channels = []
    for ch, c in rows.items():
        channels.append({
            "channel": ch,
            "hits": int(c.get("hits") or 0),
            "shadow": int(c.get("shadow") or 0),
            "recall": int(c.get("recall") or 0),
            "recall_failed": int(c.get("recall_failed") or 0),
        })
    channels.sort(key=lambda x: (-x["hits"], x["channel"]))
    return {
        "scans": int(g.get("scans") or 0),
        "hits": int(g.get("hits") or 0),
        "shadow": int(g.get("shadow") or 0),
        "recall": int(g.get("recall") or 0),
        "recall_failed": int(g.get("recall_failed") or 0),
        "channels": channels,
    }
