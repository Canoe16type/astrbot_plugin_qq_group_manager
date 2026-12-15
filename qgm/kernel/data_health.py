"""数据文件健康检查、备份、导出导入与恢复。"""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import time
import zipfile
from .storage import DATA_LOCK
from pathlib import Path

FILES = (
    "known_groups.json",
    "members.json",
    "member_stats.json",
    "member_daily_stats.json",
    "mod_verdicts.jsonl",
    "appeals.json",
    "mute_history.json",
    "recall_history.json",
    "kick_history.json",
    "group_intro_state.json",
    "variant_stats.json",
    "lexicon_state.json",
    "mod_settings.json",
    "mod_templates.json",
    "mod_rules.json",
    "mod_admins.json",
    "mod_group_meta.json",
    "member_group_prefs.json",
    "msg_formats.json",
)
MANIFEST = "backup_manifest.json"
APP_ID = "astrbot_plugin_qq_group_manager"
CATEGORIES = {
    "groups": ("known_groups.json", "members.json", "member_stats.json", "member_daily_stats.json"),
    "records": ("mod_verdicts.jsonl", "appeals.json", "mute_history.json", "recall_history.json", "kick_history.json"),
    "settings": ("mod_settings.json", "mod_templates.json", "msg_formats.json", "mod_rules.json",
                 "mod_admins.json", "mod_group_meta.json", "member_group_prefs.json", "lexicons"),
    "state": ("group_intro_state.json", "variant_stats.json", "lexicon_state.json"),
}
MAX_IMPORT_BYTES = 25 * 1024 * 1024
MAX_ENTRY_BYTES = 10 * 1024 * 1024
MAX_ENTRIES = 200
MAX_COMPRESSION_RATIO = 200


def _extra_files(root: Path) -> list[str]:
    """自定义词库按目录保存，使用 lexicons/<name>.json 相对路径。"""
    d = root / "lexicons"
    if not d.is_dir():
        return []
    return [f"lexicons/{p.name}" for p in sorted(d.glob("*.json")) if p.is_file() and not p.is_symlink()]


def _expand_files(root: Path, names) -> list[str]:
    out = []
    for name in names:
        if name == "lexicons":
            out.extend(_extra_files(root))
        elif str(name) in FILES:
            out.append(str(name))
        elif str(name).startswith("lexicons/"):
            s_name = str(name)
            if s_name.endswith(".json") and len(Path(s_name).parts) == 2 and ".." not in Path(s_name).parts:
                out.append(s_name)
    return list(dict.fromkeys(out))


def _safe_name(name: str) -> str:
    safe = Path(str(name)).name
    if safe != str(name) or not safe.startswith("qgm-backup-"):
        raise ValueError("非法备份名")
    return safe


def _backup_root(data_dir: str | Path, backup_dir: str | Path | None = None) -> Path:
    return (Path(backup_dir) if backup_dir else Path(data_dir) / "backups").resolve()


def inspect(data_dir: str | Path, log_dir: str | Path | None = None) -> dict:
    root = Path(data_dir)
    files = []
    for name in list(FILES) + _extra_files(root):
        p = root / name
        item = {"name": name, "exists": p.exists(), "bytes": 0, "error": "", "jsonl_lines": 0}
        try:
            if p.exists():
                item["bytes"] = p.stat().st_size
                if name.endswith(".jsonl"):
                    bad = 0
                    for line_no, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                        if not line.strip():
                            continue
                        item["jsonl_lines"] += 1
                        try:
                            json.loads(line)
                        except Exception as e:
                            bad += 1
                            if not item["error"]:
                                item["error"] = f"JSONL 第 {line_no} 行: {str(e)[:160]}"
                    if bad:
                        item["error"] = f"{bad} 行解析失败；{item['error']}"
                elif name.endswith(".json") and item["bytes"] <= 2_000_000:
                    parsed = json.loads(p.read_text(encoding="utf-8"))
                    if not isinstance(parsed, (dict, list)):
                        item["error"] = "JSON 根节点不是 object/array"
        except Exception as e:
            item["error"] = str(e)[:200]
        files.append(item)
    log_info = {"files": 0, "bytes": 0, "writable": None, "error": ""}
    if log_dir:
        ld = Path(log_dir)
        try:
            log_info["writable"] = bool(ld.exists() and os.access(ld, os.W_OK))
            if ld.is_dir():
                logs = list(ld.glob("*.log"))
                log_info["files"] = len(logs)
                log_info["bytes"] = sum(x.stat().st_size for x in logs)
        except Exception as e:
            log_info["error"] = str(e)[:200]
    return {
        "data_dir": str(root),
        "total_bytes": sum(x["bytes"] for x in files),
        "missing": [x["name"] for x in files if not x["exists"]],
        "errors": [x["name"] for x in files if x["error"]],
        "files": files,
        "log": log_info,
    }


REPAIR_DEFAULTS = {
    "member_group_prefs.json": {},
    "appeals.json": {"items": []},
    "onboarding_state.json": {"dismissed": False},
}


def repair_missing(data_dir: str | Path) -> list[str]:
    """只修复可安全默认可建的状态文件，不重建业务数据。"""
    root = Path(data_dir)
    repaired = []
    with DATA_LOCK:
        for name, default in REPAIR_DEFAULTS.items():
            p = root / name
            backup = None
            if p.exists():
                try:
                    json.loads(p.read_text(encoding="utf-8"))
                    continue
                except Exception:
                    backup = p.with_name(f"{p.name}.corrupt-{int(time.time())}.bak")
                    p.replace(backup)
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(default, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(p)
            repaired.append(name + ("（旧文件已备份）" if backup else ""))
    return repaired


def list_backups(data_dir: str | Path, backup_dir: str | Path | None = None) -> list[str]:
    out = _backup_root(data_dir, backup_dir)
    if not out.exists():
        return []
    return sorted([p.name for p in out.iterdir() if p.is_dir() and p.name.startswith("qgm-backup-")])


def backup_info(data_dir: str | Path, backup_dir: str | Path | None = None, include_data: bool = False,
                max_total_data: int = 4 * 1024 * 1024) -> list[dict]:
    out = _backup_root(data_dir, backup_dir)
    if not out.exists():
        return []
    rows = []
    used_data = 0
    for p in sorted(out.iterdir(), key=lambda x: x.name, reverse=True):
        if not (p.is_dir() and p.name.startswith("qgm-backup-")):
            continue
        files = []
        app = ""
        kind = "unknown"
        reason = ""
        try:
            manifest = json.loads((p / MANIFEST).read_text(encoding="utf-8"))
            files = manifest.get("files") or []
            app = manifest.get("app") or ""
            kind = manifest.get("kind") or "unknown"
            reason = manifest.get("reason") or ""
        except Exception:
            files = [f.name for f in p.iterdir() if f.is_file() and f.name != MANIFEST]
        total = sum(f.stat().st_size for f in p.iterdir() if f.is_file())
        row = {"name": p.name, "bytes": total, "files": files, "app": app, "kind": kind, "reason": reason}
        if include_data and total <= 2 * 1024 * 1024 and used_data + total <= max_total_data:
            try:
                filename, raw = export_zip(data_dir, p.name, backup_dir)
                row["filename"] = filename
                row["data"] = base64.b64encode(raw).decode("ascii")
                used_data += len(raw)
            except Exception:  # noqa: BLE001  # silent-cleanup（备份导出失败不影响列表展示）
                pass
        rows.append(row)
    return rows


def backup(data_dir: str | Path, backup_dir: str | Path | None = None, keep: int = 10,
           files: list[str] | tuple[str, ...] | None = None, kind: str = "manual",
           reason: str = "", keep_auto: int = 3, logger=None) -> str:
    with DATA_LOCK:
        return _backup_locked(data_dir, backup_dir, keep=keep, files=files, kind=kind,
                              reason=reason, keep_auto=keep_auto, logger=logger)


def _backup_locked(data_dir: str | Path, backup_dir: str | Path | None = None, keep: int = 10,
                   files: list[str] | tuple[str, ...] | None = None, kind: str = "manual",
                   reason: str = "", keep_auto: int = 3, logger=None) -> str:
    root = Path(data_dir)
    out = _backup_root(root, backup_dir)
    out.mkdir(parents=True, exist_ok=True)
    selected = tuple(_expand_files(root, files if files else tuple(FILES) + ("lexicons",)))
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() % 1_000_000:06d}"
    dest = out / f"qgm-backup-{stamp}"
    dest.mkdir(parents=True, exist_ok=False)
    copied = []
    for name in selected:
        src = root / name
        if src.exists():
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest / name)
            copied.append(name)
    (dest / MANIFEST).write_text(json.dumps({"app": APP_ID, "created_at": int(time.time()), "files": copied,
                                                "kind": kind, "reason": reason}, ensure_ascii=False), encoding="utf-8")
    if logger is not None:
        logger.info(
            f"[数据][备份] 创建 kind={kind or 'manual'} reason={reason or '-'} "
            f"name={dest.name} files={len(copied)}"
        )
    keep = max(1, int(keep))
    auto_keep = max(1, int(keep_auto))
    buckets = {"manual": [], "auto": [], "unknown": [], "import": []}
    for p in sorted([p for p in out.iterdir() if p.is_dir() and p.name.startswith("qgm-backup-")], key=lambda p: p.name):
        k = "unknown"
        try:
            k = str(json.loads((p / MANIFEST).read_text(encoding="utf-8")).get("kind") or "unknown")
        except Exception:  # noqa: BLE001  # silent-cleanup（旧备份没有 manifest）
            pass
        buckets.setdefault(k, []).append(p)
    for k, items in buckets.items():
        limit = auto_keep if k == "auto" else keep
        for old in items[:-limit]:
            shutil.rmtree(old, ignore_errors=True)
    return str(dest)


def restore_backup(data_dir: str | Path, name: str, backup_dir: str | Path | None = None,
                   logger=None) -> list[str]:
    root = Path(data_dir)
    out = _backup_root(root, backup_dir)
    safe = _safe_name(name)
    src = (out / safe).resolve()
    if src.parent != out or not src.is_dir():
        raise ValueError("备份不存在")
    auto = backup(root, out, keep=10, kind="auto", reason="before-restore", logger=logger)
    restored = []
    try:
        for f in list(FILES) + _extra_files(src):
            p = (src / f).resolve()
            try: p.relative_to(src)
            except ValueError: raise ValueError(f"非法恢复路径: {f}")
            if p.exists():
                dst = (root / f).resolve()
                try: dst.relative_to(root.resolve())
                except ValueError: raise ValueError(f"非法恢复路径: {f}")
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dst)
                restored.append(f)
        return restored
    except Exception:
        # 恢复中途失败：用恢复前自动备份回滚，避免留下半新半旧数据
        rollback = Path(auto)
        if rollback.is_dir():
            for f in list(FILES) + _extra_files(rollback):
                p = (rollback / f).resolve()
                try: p.relative_to(rollback.resolve())
                except ValueError: raise ValueError(f"非法回滚路径: {f}")
                if p.exists():
                    dst = (root / f).resolve()
                    try: dst.relative_to(root.resolve())
                    except ValueError: raise ValueError(f"非法回滚路径: {f}")
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dst)
            if logger is not None:
                logger.warning(f"[数据][备份] 恢复失败，已回滚到恢复前备份 name={Path(auto).name}")
        raise


def delete_backup(data_dir: str | Path, name: str, backup_dir: str | Path | None = None) -> None:
    src = _backup_root(data_dir, backup_dir) / _safe_name(name)
    if not src.is_dir():
        raise ValueError("备份不存在")
    shutil.rmtree(src)


def export_zip(data_dir: str | Path, name: str, backup_dir: str | Path | None = None) -> tuple[str, bytes]:
    root = _backup_root(data_dir, backup_dir)
    safe = _safe_name(name)
    src = root / safe
    if not src.is_dir():
        raise ValueError("备份不存在")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in src.iterdir():
            if p.is_file() and p.name in FILES + (MANIFEST,):
                z.write(p, arcname=p.name)
        for rel in _extra_files(src):
            z.write(src / rel, arcname=rel)
    return f"{APP_ID}-{safe}.zip", buf.getvalue()


def import_zip(data_dir: str | Path, name: str, raw: bytes, backup_dir: str | Path | None = None) -> list[str]:
    if len(raw) > MAX_IMPORT_BYTES:
        raise ValueError("备份文件过大")
    root = Path(data_dir)
    out = _backup_root(root, backup_dir)
    src = out / _safe_name(name)
    if src.exists():
        raise ValueError("备份名已存在")
    src.mkdir(parents=True, exist_ok=False)
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            infos = z.infolist()
            if len(infos) > MAX_ENTRIES:
                raise ValueError("备份条目过多")
            for info in infos:
                if info.file_size > MAX_ENTRY_BYTES:
                    raise ValueError(f"单个文件过大: {info.filename}")
                if info.compress_size and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO:
                    raise ValueError(f"压缩比异常: {info.filename}")
            if MANIFEST in z.namelist():
                man = json.loads(z.read(MANIFEST).decode("utf-8"))
                if man.get("app") not in (None, APP_ID):
                    raise ValueError("不是本插件的备份包")
            if sum(i.file_size for i in infos) > MAX_IMPORT_BYTES:
                raise ValueError("解压后过大")
            for info in z.infolist():
                fname = info.filename
                allowed = fname in FILES + (MANIFEST,) or (
                    fname.startswith("lexicons/") and len(Path(fname).parts) == 2
                )
                if not allowed or ".." in Path(fname).parts or Path(fname).is_absolute():
                    raise ValueError(f"不允许的文件: {fname}")
                (src / fname).parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as f, open(src / fname, "wb") as out_f:
                    out_f.write(f.read())
        # 导入的备份统一标记为 import，保留原 kind 到 source_kind
        man_path = src / MANIFEST
        try:
            manifest = json.loads(man_path.read_text(encoding="utf-8")) if man_path.exists() else {}
        except Exception:
            manifest = {}
        manifest = manifest if isinstance(manifest, dict) else {}
        manifest["source_kind"] = manifest.get("kind") or ""
        manifest["kind"] = "import"
        manifest["reason"] = "imported"
        manifest["app"] = manifest.get("app") or APP_ID
        man_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        # 导入只把备份加入列表，不覆盖当前数据；恢复由 restore_backup 负责
        return [f for f in FILES if (src / f).exists()]
    except Exception:
        shutil.rmtree(src, ignore_errors=True)
        raise
