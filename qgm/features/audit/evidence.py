"""图片证据：受控下载、限额保存、按保留期/配额清理。"""
from __future__ import annotations

import asyncio
import hashlib
import os
import time
from pathlib import Path

import httpx

from .media import is_safe_media_url

_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
        "image/gif": ".gif", "image/bmp": ".bmp"}


def _cfg(host, key: str, default):
    try:
        return host._read_config_value(("moderation", key), default=default, legacy_keys=(key,))
    except Exception:  # noqa: BLE001  # silent-cleanup
        return default


def enabled(host) -> bool:
    return bool(_cfg(host, "save_images", False))


def _root(host) -> Path:
    return Path(host._plugin_data_dir()) / "image_evidence"


def _max_bytes(host) -> int:
    try:
        return max(1, int(_cfg(host, "image_max_mb", 5))) * 1024 * 1024
    except Exception:  # noqa: BLE001  # silent-cleanup
        return 5 * 1024 * 1024


async def save_images(host, group: str, urls: list[str]) -> list[dict]:
    """只下载已通过 URL 安全校验的图片；任何失败都跳过，不影响审核。"""
    if not enabled(host) or not urls:
        return []
    out: list[dict] = []
    root = _root(host)
    root.mkdir(parents=True, exist_ok=True)
    cap = _max_bytes(host)
    async with httpx.AsyncClient(timeout=httpx.Timeout(15, connect=5), follow_redirects=False) as client:
        for url in urls[:4]:
            if not is_safe_media_url(url, resolve_dns=True):
                continue
            try:
                async with client.stream("GET", url) as r:
                    if r.status_code != 200:
                        continue
                    mime = str(r.headers.get("content-type") or "").split(";")[0].strip().lower()
                    if not mime.startswith("image/"):
                        continue
                    try:
                        length = int(r.headers.get("content-length") or 0)
                    except Exception:  # noqa: BLE001  # silent-cleanup
                        length = 0
                    if length and length > cap:
                        continue
                    h = hashlib.sha256()
                    data = bytearray()
                    async for chunk in r.aiter_bytes(64 * 1024):
                        data.extend(chunk)
                        h.update(chunk)
                        if len(data) > cap:
                            data = bytearray()
                            break
                    if not data:
                        continue
                    digest = h.hexdigest()[:24]
                    ext = _EXT.get(mime, ".img")
                    name = f"{int(time.time() * 1000)}_{digest}{ext}"
                    day = time.strftime("%Y-%m-%d")
                    folder = root / day
                    folder.mkdir(parents=True, exist_ok=True)
                    tmp = folder / (name + ".part")
                    tmp.write_bytes(bytes(data))
                    target = folder / name
                    tmp.replace(target)
                    out.append({
                        "file": f"{day}/{name}", "mime": mime, "size": len(data),
                        "sha256": h.hexdigest(), "saved_at": int(time.time()),
                    })
            except Exception as e:  # noqa: BLE001  # silent-cleanup（证据失败不影响审核）
                try:
                    host.logger.warning(f"[图片证据][跳过] {type(e).__name__}: {e}")
                except Exception:  # noqa: BLE001  # silent-cleanup
                    pass
    await asyncio.to_thread(cleanup, host)
    return out


def cleanup(host) -> dict:
    """删除过期文件；再按最早 mtime 删除，直到总大小低于配额。"""
    root = _root(host)
    if not root.exists():
        return {"removed": 0, "kept": 0, "bytes": 0}
    try:
        days = max(1, int(_cfg(host, "image_keep_days", 7)))
    except Exception:  # noqa: BLE001  # silent-cleanup
        days = 7
    try:
        quota = max(1, int(_cfg(host, "image_quota_mb", 200))) * 1024 * 1024
    except Exception:  # noqa: BLE001  # silent-cleanup
        quota = 200 * 1024 * 1024
    cutoff = time.time() - days * 86400
    files = [p for p in root.rglob("*") if p.is_file() and not p.name.endswith(".part")]
    removed = 0
    for p in list(files):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink()
                removed += 1
        except Exception:  # noqa: BLE001  # silent-cleanup
            pass
    files = [p for p in root.rglob("*") if p.is_file() and not p.name.endswith(".part")]
    total = sum(p.stat().st_size for p in files)
    if total > quota:
        for p in sorted(files, key=lambda x: x.stat().st_mtime):
            if total <= quota:
                break
            try:
                total -= p.stat().st_size
                p.unlink()
                removed += 1
            except Exception:  # noqa: BLE001  # silent-cleanup
                pass
    if removed:
        try: host.logger.info(f"[图片证据][清理] removed={removed} bytes={max(0, total)}")
        except Exception:  # noqa: BLE001  # silent-cleanup
            pass
    return {"removed": removed, "kept": len(files) - removed, "bytes": max(0, total)}


def remove_record(host, record: dict) -> int:
    """删除某条判定记录引用的图片证据；返回删除数量。"""
    root = _root(host).resolve()
    removed = 0
    for e in list(record.get("evidence") or []):
        try:
            path = (root / str(e.get("file") or "")).resolve()
            path.relative_to(root)
            if path.is_file():
                path.unlink()
                removed += 1
        except Exception:  # noqa: BLE001  # silent-cleanup
            pass
    return removed


def stats(host) -> dict:
    root = _root(host)
    files = [p for p in root.rglob("*") if p.is_file() and not p.name.endswith(".part")] if root.exists() else []
    total = sum(p.stat().st_size for p in files)
    try: days = int(_cfg(host, "image_keep_days", 7))
    except Exception:  # noqa: BLE001  # silent-cleanup
        days = 7
    try: quota = int(_cfg(host, "image_quota_mb", 200))
    except Exception:  # noqa: BLE001  # silent-cleanup
        quota = 200
    return {"files": len(files), "bytes": total, "quota_bytes": quota * 1024 * 1024,
            "keep_days": days, "enabled": enabled(host)}
