"""插件数据文件清单/删除（严格限制在插件自己的 data_dir 内）。"""
from __future__ import annotations
import os
import time
from pathlib import Path


def _rel_ok(root: Path, rel: str) -> Path | None:
    raw = str(rel or "").replace("\\", "/").strip()
    if not raw or raw.startswith("/") or ".." in raw.split("/"):
        return None
    base = root.resolve()
    target = (base / raw).resolve()
    try:
        target.relative_to(base)
    except Exception:
        return None
    return target


DB_ROLES = {
    "qgm2.sqlite3": {"role": "main", "label": "主数据库", "description": "全部业务数据：群设置、成员档案、群规、词库、模板、判定/申诉、审计日志等", "warning": "删除将清空全部数据文件并重建空库"},
    "qgm2.sqlite3-wal": {"role": "wal", "label": "WAL 预写日志", "description": "SQLite WAL 预写日志：最近尚未合并进主库的事务记录；删除前会先 checkpoint 合并回主库", "warning": "将先合并 WAL 到主库再删除，不会清空业务数据"},
    "qgm2.sqlite3-shm": {"role": "shm", "label": "共享内存索引", "description": "SQLite 共享内存索引：临时加速文件，不保存业务数据；删除后自动重建", "warning": "临时索引文件，删除后自动重建，不影响业务数据"},
}


def db_role_of(rel: str) -> dict | None:
    return DB_ROLES.get(str(rel or "").replace("\\", "/"))


def category_of(rel: str) -> str:
    top = rel.split("/", 1)[0] if "/" in rel else ""
    if rel.startswith("qgm2.sqlite3"):
        return "database"
    return {"logs": "logs", "backups": "backups", "evidence": "evidence", "templates": "templates"}.get(top, "other")


def list_data_files(root_dir) -> dict:
    root = Path(root_dir); root.mkdir(parents=True, exist_ok=True)
    files = []; total = 0
    for p in sorted(root.rglob("*")):
        try:
            if p.is_symlink() or not p.is_file():
                continue
            rel = p.relative_to(root).as_posix()
            size = p.stat().st_size; mtime = p.stat().st_mtime
        except Exception:
            continue
        total += size
        role = db_role_of(rel)
        item = {"path": rel, "name": p.name, "category": category_of(rel), "size": size, "mtime": mtime}
        if role:
            item.update({"db_role": role["role"], "db_label": role["label"], "description": role["description"], "warning": role["warning"]})
        files.append(item)
    cats = {}
    for f in files:
        c = f["category"]; cats.setdefault(c, {"count": 0, "size": 0}); cats[c]["count"] += 1; cats[c]["size"] += f["size"]
    return {"files": files, "count": len(files), "total_size": total, "categories": cats}


def delete_one(root_dir, rel: str) -> tuple[str, int]:
    """删除单个文件；返回 (规范化相对路径, 删除字节数)。数据库相关由调用方另行重建。"""
    root = Path(root_dir); target = _rel_ok(root, rel)
    if target is None:
        raise ValueError("非法文件路径")
    if target == root or not target.is_file() or target.is_symlink():
        raise FileNotFoundError("文件不存在")
    size = target.stat().st_size
    target.unlink()
    # 清理空子目录（不动数据根目录）
    parent = target.parent
    try:
        while parent != root.resolve() and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir(); parent = parent.parent
    except Exception:
        pass
    return target.relative_to(root.resolve()).as_posix(), size


def is_db_path(rel: str) -> bool:
    return str(rel or "").replace("\\", "/") == "qgm2.sqlite3"


def clear_all(root_dir) -> tuple[int, int]:
    root = Path(root_dir); root.mkdir(parents=True, exist_ok=True)
    n = 0; total = 0
    for p in list(root.rglob("*")):
        try:
            if p.is_symlink() or not p.is_file(): continue
            total += p.stat().st_size; p.unlink(); n += 1
        except Exception:
            pass
    # 清理空目录但保留根目录
    for d in sorted([x for x in root.rglob("*") if x.is_dir()], key=lambda x: len(x.parts), reverse=True):
        try:
            if not any(d.iterdir()): d.rmdir()
        except Exception:
            pass
    return n, total
