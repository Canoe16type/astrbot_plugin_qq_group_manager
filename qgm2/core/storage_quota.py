"""插件数据目录累计占用上限与清理。"""
from __future__ import annotations
import time
from pathlib import Path


def dir_size_bytes(root_dir) -> int:
    root = Path(root_dir); total = 0
    try:
        for p in root.rglob("*"):
            try:
                if p.is_file() and not p.is_symlink():
                    total += p.stat().st_size
            except Exception:
                continue
    except Exception:
        pass
    return total


def _prune_evidence(store, evidence, max_remove: int = 0) -> int:
    removed = 0
    try:
        conn = store._connect()
    except Exception:
        return 0
    try:
        rows = conn.execute("SELECT rel_path FROM evidence ORDER BY created_at ASC").fetchall()
        for row in rows:
            rel = row["rel_path"] if isinstance(row, dict) or hasattr(row, "keys") else row[0]
            if evidence is not None:
                try:
                    p = evidence._resolve_inside(rel)
                    if p.exists() and not p.is_symlink(): p.unlink()
                except Exception:
                    pass
            try:
                conn.execute("DELETE FROM evidence WHERE rel_path=?", (rel,)); removed += 1
            except Exception:
                pass
            if max_remove and removed >= max_remove: break
            if dir_size_bytes(Path(store.db_path).parent) < 0: break
        conn.commit()
    finally:
        try: conn.close()
        except Exception: pass
    return removed


def enforce_storage_quota(store, data_dir, evidence=None, limit_mb: int = 0) -> dict:
    """超过累计占用上限时按优先级清理最旧数据；返回清理统计。limit_mb<=0 表示不限。"""
    root = Path(data_dir)
    limit_bytes = int(limit_mb or 0) * 1024 * 1024
    before = dir_size_bytes(root)
    out = {"limit_mb": int(limit_mb or 0), "before": before, "after": before, "removed_bytes": 0,
           "logs": 0, "backups": 0, "evidence": 0, "audit": 0, "verdicts": 0}
    if limit_bytes <= 0 or before <= limit_bytes:
        out["over"] = False
        return out
    out["over"] = True

    def _need():
        return dir_size_bytes(root) > limit_bytes

    # 1) 旧日志：保留最新一个日志文件，其余从旧到新删
    try:
        logdir = root / "logs"
        files = [p for p in logdir.rglob("*.log") if p.is_file() and not p.is_symlink()]
        files.sort(key=lambda p: p.stat().st_mtime)
        for p in files[:-1]:
            if not _need(): break
            try:
                p.unlink(); out["logs"] += 1
            except Exception: pass
    except Exception: pass
    # 2) 旧备份：保留最新 1 个 sqlite 备份
    try:
        bdir = root / "backups"
        files = [p for p in bdir.glob("*.sqlite3") if p.is_file() and not p.is_symlink()]
        files.sort(key=lambda p: p.stat().st_mtime)
        for p in files[:-1]:
            if not _need(): break
            try:
                p.unlink()
                meta = p.with_suffix(p.suffix + ".json")
                if meta.exists(): meta.unlink()
                out["backups"] += 1
            except Exception: pass
    except Exception: pass
    # 3) 旧证据：从最旧删，文件 + DB 记录一起删
    if _need():
        try:
            conn = store._connect()
            rows = conn.execute("SELECT rel_path FROM evidence ORDER BY created_at ASC").fetchall()
            for row in rows:
                if not _need(): break
                rel = row["rel_path"] if hasattr(row, "keys") else row[0]
                try:
                    if evidence is not None:
                        p = evidence._resolve_inside(rel)
                        if p.exists() and not p.is_symlink(): p.unlink()
                except Exception: pass
                try:
                    conn.execute("DELETE FROM evidence WHERE rel_path=?", (rel,));
                    out["evidence"] += 1
                except Exception: pass
            conn.commit(); conn.close()
        except Exception: pass
    # 4) 旧审计记录：每次删最旧 25%，最多几轮
    if _need():
        try:
            for _ in range(6):
                if not _need(): break
                conn = store._connect()
                try:
                    n = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
                    if n <= 5: break
                    cut = max(1, n // 4)
                    ids = [r[0] for r in conn.execute("SELECT id FROM audit_log ORDER BY id ASC LIMIT ?", (cut,)).fetchall()]
                    if not ids: break
                    conn.execute("DELETE FROM audit_log WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)
                    conn.commit(); out["audit"] += len(ids)
                finally:
                    try: conn.close()
                    except Exception: pass
        except Exception: pass
    # 5) 旧判定记录：删最旧 25%，最多几轮
    if _need():
        try:
            for _ in range(6):
                if not _need(): break
                conn = store._connect()
                try:
                    n = conn.execute("SELECT COUNT(*) FROM verdicts").fetchone()[0]
                    if n <= 5: break
                    cut = max(1, n // 4)
                    ids = [r[0] for r in conn.execute("SELECT id FROM verdicts ORDER BY id ASC LIMIT ?", (cut,)).fetchall()]
                    if not ids: break
                    conn.execute("DELETE FROM verdicts WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)
                    conn.commit(); out["verdicts"] += len(ids)
                finally:
                    try: conn.close()
                    except Exception: pass
            # 删了行后回收数据库空间
            try:
                conn = store._connect(); conn.execute("VACUUM"); conn.close()
            except Exception: pass
        except Exception: pass
    after = dir_size_bytes(root)
    out["after"] = after; out["removed_bytes"] = max(0, before - after)
    out["over"] = after > limit_bytes
    return out
