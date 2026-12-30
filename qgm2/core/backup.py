"""SQLite backup helpers (standard library only)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path

KIND_LABELS = {
    "auto": "自动定时备份",
    "manual": "手动创建",
    "import": "导入",
    "restore": "恢复前自动备份",
    "migration": "导入 1.x 前自动备份",
    "repair": "修复前自动备份",
    "unknown": "历史备份（未记录来源）",
}
REASON_LABELS = {
    "scheduled": "定时调度自动创建",
    "manual": "管理员手动点击创建",
    "before_restore": "恢复备份前自动创建",
    "before_import_1x": "导入 1.x 数据前自动创建",
    "before_repair": "一键修复前自动创建",
    "import": "用户导入的备份文件",
}
MAX_IMPORT_BYTES = 32 * 1024 * 1024


def _meta_path(sqlite_path: Path) -> Path:
    return sqlite_path.with_name(sqlite_path.name + ".json")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_meta(path: Path, data: dict) -> None:
    try:
        _meta_path(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _read_meta(path: Path) -> dict:
    mp = _meta_path(path)
    if mp.is_file() and not mp.is_symlink():
        try:
            return json.loads(mp.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def backup_sqlite(store, backup_dir: Path, *, kind: str = "manual", reason: str = "", note: str = "") -> dict:
    backup_dir = Path(backup_dir); backup_dir.mkdir(parents=True, exist_ok=True)
    from .timeutil import now_local
    stamp = now_local().strftime("%Y%m%d-%H%M%S-") + f"{int((time.time() % 1) * 1000000):06d}"
    out = backup_dir / f"qgm2-backup-{stamp}.sqlite3"
    src = store._connect()
    dst = sqlite3.connect(str(out))
    try:
        src.backup(dst)
    finally:
        dst.close(); src.close()
    digest = _sha256(out)
    created_at = int(time.time())
    meta = {"name": out.name, "size": out.stat().st_size, "sha256": digest, "kind": kind or "manual",
            "reason": reason or "", "note": note or "", "created_at": created_at}
    _write_meta(out, meta)
    return {"name": out.name, "size": meta["size"], "sha256": digest, "kind": meta["kind"],
            "reason": meta["reason"], "reason_label": REASON_LABELS.get(meta["reason"], meta["reason"]),
            "kind_label": KIND_LABELS.get(meta["kind"], meta["kind"]), "created_at": created_at,
            "path": str(out)}


def list_backups(backup_dir: Path) -> list[dict]:
    backup_dir = Path(backup_dir)
    if not backup_dir.exists():
        return []
    out = []
    for p in sorted(backup_dir.glob("qgm2-backup-*.sqlite3"), key=lambda x: x.stat().st_mtime if x.exists() else 0, reverse=True):
        if p.is_file() and not p.is_symlink():
            meta = _read_meta(p)
            kind = str(meta.get("kind") or "unknown")
            reason = str(meta.get("reason") or "")
            out.append({
                "name": p.name, "size": p.stat().st_size,
                "created_at": int(meta.get("created_at") or p.stat().st_mtime),
                "kind": kind, "kind_label": KIND_LABELS.get(kind, kind or KIND_LABELS["unknown"]),
                "reason": reason, "reason_label": REASON_LABELS.get(reason, reason),
                "note": str(meta.get("note") or ""),
            })
    return out[:100]


def restore_sqlite(store, backup_dir: Path, name: str) -> dict:
    """Restore a backup after validating path and integrity; creates safety backup first."""
    backup_dir = Path(backup_dir).resolve()
    if not name or Path(name).name != name or not name.startswith("qgm2-backup-") or not name.endswith(".sqlite3"):
        raise ValueError("invalid backup name")
    src_path = (backup_dir / name).resolve()
    try:
        src_path.relative_to(backup_dir)
    except ValueError:
        raise ValueError("backup path outside root")
    if not src_path.is_file() or src_path.is_symlink():
        raise FileNotFoundError("backup not found")
    check = sqlite3.connect(str(src_path))
    try:
        row = check.execute("PRAGMA quick_check").fetchone()
        if not row or str(row[0]).lower() != "ok":
            raise ValueError("backup integrity check failed")
    finally:
        check.close()
    safety = backup_sqlite(store, backup_dir, kind="restore", reason="before_restore")
    src = sqlite3.connect(str(src_path))
    dst = store._connect()
    try:
        src.backup(dst)
        dst.commit()
    finally:
        src.close(); dst.close()
    return {"restored": name, "safety_backup": safety}


def delete_backup(backup_dir: Path, name: str) -> bool:
    backup_dir = Path(backup_dir).resolve()
    if not name or Path(name).name != name or not name.startswith("qgm2-backup-") or not name.endswith(".sqlite3"):
        raise ValueError("备份名不合法")
    target = (backup_dir / name).resolve()
    try:
        target.relative_to(backup_dir)
    except ValueError:
        raise ValueError("备份路径非法")
    if not target.is_file() or target.is_symlink():
        raise FileNotFoundError("备份不存在")
    target.unlink()
    try:
        mp = _meta_path(target)
        if mp.is_file() and not mp.is_symlink():
            mp.unlink()
    except Exception:
        pass
    return True


def import_backup(backup_dir: Path, filename: str, raw: bytes, *, reason: str = "import") -> dict:
    backup_dir = Path(backup_dir); backup_dir.mkdir(parents=True, exist_ok=True)
    if not raw:
        raise ValueError("备份文件为空")
    if len(raw) > MAX_IMPORT_BYTES:
        raise ValueError("备份文件超过 32MB 限制")
    if not raw.startswith(b"SQLite format 3\x00"):
        raise ValueError("不是有效的 SQLite 备份文件")
    orig = Path(str(filename or "")).name
    if orig.startswith("qgm2-backup-") and orig.endswith(".sqlite3"):
        name = orig
    else:
        from .timeutil import now_local
        stamp = now_local().strftime("%Y%m%d-%H%M%S-") + f"{int((time.time() % 1) * 1000000):06d}"
        name = f"qgm2-backup-import-{stamp}.sqlite3"
    dest = (backup_dir / name).resolve()
    try:
        dest.relative_to(backup_dir.resolve())
    except ValueError:
        raise ValueError("备份路径非法")
    if dest.exists():
        raise ValueError("已有同名备份，请先重命名或删除旧备份")
    dest.write_bytes(raw)
    try:
        conn = sqlite3.connect(str(dest))
        try:
            row = conn.execute("PRAGMA quick_check").fetchone()
            if not row or str(row[0]).lower() != "ok":
                raise ValueError("备份完整性校验失败")
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not ({"groups", "settings", "verdicts"} & tables):
                raise ValueError("不是 QQ 群管 2.0 的数据库备份")
        finally:
            conn.close()
    except Exception:
        try: dest.unlink()
        except Exception: pass
        raise
    digest = _sha256(dest); created_at = int(time.time())
    meta = {"name": name, "size": dest.stat().st_size, "sha256": digest, "kind": "import",
            "reason": reason or "import", "note": f"原始文件：{orig or name}", "created_at": created_at}
    _write_meta(dest, meta)
    return {"name": name, "size": meta["size"], "sha256": digest, "kind": "import",
            "kind_label": KIND_LABELS["import"], "reason": meta["reason"],
            "reason_label": REASON_LABELS.get(meta["reason"], meta["reason"]),
            "note": meta["note"], "created_at": created_at}


def prune_backups(backup_dir: Path, keep_days: int = 7, keep_max: int = 20) -> dict:
    """Delete expired backups and cap count; never delete symlinks or outside files."""
    backup_dir = Path(backup_dir)
    if not backup_dir.exists():
        return {"removed": 0, "kept": 0}
    files = [p for p in backup_dir.glob("qgm2-backup-*.sqlite3") if p.is_file() and not p.is_symlink()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    keep_days = max(1, int(keep_days)); keep_max = max(1, int(keep_max))
    cutoff = time.time() - keep_days * 86400
    removed = 0
    for i, p in enumerate(files):
        try:
            if i >= keep_max or p.stat().st_mtime < cutoff:
                p.unlink(); removed += 1
                mp = _meta_path(p)
                if mp.is_file() and not mp.is_symlink():
                    mp.unlink()
        except Exception:
            continue
    # clean orphan metadata files
    for mp in backup_dir.glob("qgm2-backup-*.sqlite3.json"):
        try:
            base = mp.with_name(mp.name[:-5])
            if not base.exists() and mp.is_file() and not mp.is_symlink():
                mp.unlink()
        except Exception:
            continue
    kept = sum(1 for p in backup_dir.glob("qgm2-backup-*.sqlite3") if p.is_file())
    return {"removed": removed, "kept": kept}


def backup_file_path(backup_dir: Path, name: str) -> Path:
    """Resolve a backup file path with the same strict safety checks as restore."""
    backup_dir = Path(backup_dir).resolve()
    if not name or Path(name).name != name or not name.startswith("qgm2-backup-") or not name.endswith(".sqlite3"):
        raise ValueError("备份名不合法")
    target = (backup_dir / name).resolve()
    try:
        target.relative_to(backup_dir)
    except ValueError:
        raise ValueError("备份路径非法")
    if not target.is_file() or target.is_symlink():
        raise FileNotFoundError("备份不存在")
    return target
