"""配置路径读取与消息模板格式文件。

这里的函数只做纯读取/落盘，不持有插件状态；host 仅用于数据目录和日志。
"""

from __future__ import annotations
from qgm.kernel.storage import DATA_LOCK

import json
import os


def read_path(config: dict, path: tuple[str, ...], missing=None):
    """按路径读取嵌套配置，找不到返回 missing。"""
    current = config
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return missing
        current = current[key]
    return current


def read_config_value(config: dict, primary_path: tuple[str, ...], default=None,
                      legacy_keys: tuple[str, ...] = ()):
    """优先读新分组路径，读不到回退旧扁平 key，最后用默认值。"""
    missing = object()
    value = read_path(config, primary_path, missing)
    if value is not missing and value is not None:
        return value
    for legacy_key in legacy_keys:
        value = config.get(legacy_key, missing)
        if value is not missing and value is not None:
            return value
    return default


def tpl_formats_path(host) -> str:
    return os.path.join(host._plugin_data_dir(), "msg_formats.json")


def load_tpl_formats(host) -> dict:
    try:
        with open(tpl_formats_path(host), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if isinstance(v, dict)}
    except FileNotFoundError:
        return {}
    except Exception as e:
        host.logger.warning(f"读取消息模板格式失败，全部按纯文本处理: {e}")
    return {}


def save_tpl_formats(host, formats: dict) -> None:
    path = tpl_formats_path(host)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with DATA_LOCK:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(formats, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)  # 原子替换，避免写一半损坏格式文件


def tpl_format(formats: dict, key: str, kinds: tuple[str, ...]) -> str:
    meta = formats.get(key) or {}
    kind = str(meta.get("type") or "markdown").strip().lower()
    return kind if kind in kinds else "markdown"


def tpl_keys(host) -> set[str]:
    schema = host._conf_schema()
    group = schema.get("templates") if isinstance(schema.get("templates"), dict) else {}
    items = group.get("items") if isinstance(group.get("items"), dict) else {}
    return {k for k, v in items.items() if isinstance(v, dict)}
