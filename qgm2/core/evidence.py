"""Image evidence storage (stdlib only, no Pillow)."""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

ALLOWED_MIME = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
    "image/gif": ".gif", "image/bmp": ".bmp",
}


class EvidenceService:
    """类 EvidenceService：evidence 模块的数据/业务对象。"""
    def __init__(self, store, data_dir: Path, *, max_bytes: int = 20 * 1024 * 1024, keep_days: int = 7,
                 quota_bytes: int = 200 * 1024 * 1024):
        self.store = store
        self.root = (Path(data_dir) / "evidence").resolve()
        self.max_bytes = max(1, int(max_bytes))
        self.keep_days = max(1, int(keep_days))
        self.quota_bytes = max(1, int(quota_bytes))

    def _resolve_inside(self, rel_path: str) -> Path:
        p = (self.root / rel_path).resolve()
        try: p.relative_to(self.root)
        except ValueError: raise ValueError("path outside evidence root")
        return p

    def save(self, group_id: str, data: bytes, mime: str, verdict_id: int = 0, target_id: str = "", tag: str = "") -> dict:
        if mime not in ALLOWED_MIME:
            raise ValueError("mime not allowed")
        if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
            raise ValueError("empty image")
        if len(data) > self.max_bytes:
            raise ValueError("image too large")
        digest = hashlib.sha256(bytes(data)).hexdigest()
        from .timeutil import now_local
        import re as _re
        _now = now_local()
        day = _now.strftime("%Y%m%d")
        _gtail = _re.sub(r"[^0-9A-Za-z]", "", str(group_id).split("::")[-1])[-6:] or "group"
        _utail = _re.sub(r"[^0-9A-Za-z]", "", str(target_id))[-6:] or "m0"
        _tag = _re.sub(r"[^0-9A-Za-z_-]", "", str(tag or "ev"))[:12] or "ev"
        _ext = ALLOWED_MIME[mime]
        # 可读命名：日期目录/证据类型_时分秒_群尾号_成员尾号_判定ID_内容哈希短码.ext
        rel = f"{day}/{_tag}_{_now.strftime('%H%M%S')}_{_gtail}_{_utail}_v{int(verdict_id or 0)}_{digest[:10]}{_ext}"
        dest = self._resolve_inside(rel)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            self._enforce_quota(len(data))
        if dest.exists():
            eid = self.store.get_evidence_id(group_id, rel)
            return {"rel_path": rel, "size": len(data), "mime": mime, "reused": True, "id": eid}
        dest.write_bytes(bytes(data))
        eid = self.store.add_evidence(group_id, rel, mime, len(data), verdict_id)
        return {"rel_path": rel, "size": len(data), "mime": mime, "reused": False, "id": eid}

    def _enforce_quota(self, incoming: int) -> None:
        stats = self.store.evidence_stats()
        total = int(stats.get("total_bytes") or stats.get("bytes") or 0)
        if total + incoming <= self.quota_bytes:
            return
        need = total + incoming - self.quota_bytes
        freed = 0
        with self.store._connect() as conn:
            rows = conn.execute("SELECT rel_path, size FROM evidence ORDER BY created_at ASC").fetchall()
            for row in rows:
                if freed >= need: break
                try:
                    p = self._resolve_inside(row["rel_path"])
                    if p.exists() and not p.is_symlink(): p.unlink()
                except Exception:
                    pass
                conn.execute("DELETE FROM evidence WHERE rel_path=?", (row["rel_path"],))
                freed += int(row["size"] or 0)
            conn.commit()
        if incoming > self.quota_bytes:
            raise ValueError("evidence quota exceeded")

    def cleanup(self) -> dict:
        cutoff = time.time() - self.keep_days * 86400
        removed = 0
        with self.store._connect() as conn:
            rows = conn.execute("SELECT rel_path FROM evidence WHERE created_at < ?", (cutoff,)).fetchall()
            for row in rows:
                try:
                    p = self._resolve_inside(row["rel_path"])
                    if p.exists() and not p.is_symlink(): p.unlink()
                except Exception:
                    pass
                conn.execute("DELETE FROM evidence WHERE rel_path=?", (row["rel_path"],))
                removed += 1
            conn.commit()
        return {"removed": removed, "stats": self.store.evidence_stats()}
