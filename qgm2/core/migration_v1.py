"""1.x -> 2.0 数据文件自动适配迁移（只补缺失，不覆盖已有 2.0 数据）。"""
from __future__ import annotations
import base64
import hashlib
import re
import json
import shutil
import time
from datetime import datetime
from pathlib import Path

DEFAULT_IMAGE = {"source": "url", "url": "", "path": "", "html": "", "width": 0, "height": 0}
_SETTING_RENAME = {"variant_check": "variant_enabled"}


def _jd(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return default


def _canon(pid: str, raw: str) -> str:
    return f"{pid or 'default'}::{raw}"


def _iso(ts) -> str:
    try:
        t = float(ts)
        d = datetime.fromtimestamp(t).astimezone()
        return d.strftime("%Y-%m-%dT%H:%M:%S%z")
    except Exception:
        return str(ts or "")


def find_v1_data_dir(v2_data_dir: Path) -> Path | None:
    cands = [Path(v2_data_dir).parent / "astrbot_plugin_qq_group_manager", Path(v2_data_dir)]
    for p in cands:
        try:
            if p.is_dir() and ((p / "mod_settings.json").exists() or (p / "known_groups.json").exists() or (p / "members.json").exists()):
                # 同目录（原地覆盖升级）也允许迁移：迁移器只补缺失项，不覆盖已有 2.0 数据
                return p
        except Exception:
            continue
    return None


def migrate_v1_data(store, v2_data_dir, old_dir: Path | None = None) -> dict:
    """执行 1.x -> 2.0 适配迁移；返回统计。幂等：只插入缺失项，不删除/覆盖 v2 数据。"""
    v2_data_dir = Path(v2_data_dir); old = Path(old_dir) if old_dir else find_v1_data_dir(v2_data_dir)
    summary = {"found": bool(old), "old_dir": str(old) if old else "", "groups": 0, "members": 0, "admins": 0,
               "settings": 0, "rules": 0, "templates": 0, "verdicts": 0, "appeals": 0, "lexicons": 0,
               "evidence_files": 0, "log_files": 0, "skipped": []}
    if not old or not old.is_dir():
        return summary
    meta = _jd(old / "mod_group_meta.json", {}) or {}
    meta_groups = meta.get("groups") if isinstance(meta.get("groups"), dict) else {}
    known = _jd(old / "known_groups.json", {}) or {}
    bots = set((meta.get("bots") or {}).keys()) | {"default"}
    _RAW_RE = re.compile(r"^[0-9A-Fa-f]{16,64}$")
    def _valid_raw(raw) -> bool:
        return bool(_RAW_RE.match(str(raw or "").strip()))
    pid_by_raw = {}
    alias_by_raw = {}
    # known_groups.json 的 value 实际是平台实例名（如 default / 平台实例名），不能当群名！
    for raw, val in (known.items() if isinstance(known, dict) else []):
        raw = str(raw or "").strip(); val = str(val or "").strip()
        if not _valid_raw(raw):
            continue
        if val and (val in bots or val == "default" or not val.startswith(("群", "测试"))):
            pid_by_raw.setdefault(raw, val if (val in bots) else "default")
    for raw, info in meta_groups.items():
        raw = str(raw or "").strip()
        if not _valid_raw(raw): continue
        if isinstance(info, dict):
            pid = str(info.get("platform_id") or "").strip()
            if pid and (pid in bots or pid == "default"): pid_by_raw[raw] = pid
            elif raw not in pid_by_raw: pid_by_raw[raw] = "default"
            name = str(info.get("name") or "").strip()
            state = str(info.get("name_state") or "ok").lower()
            # 仅使用成功获取到的真实群名；过滤 default/平台实例名/32位openid 这类伪群名
            if name and state in ("ok", "") and name.lower() != "default" and not _valid_raw(name) and name != pid_by_raw.get(raw):
                alias_by_raw[raw] = name
    def gid_of(raw: str) -> str:
        raw = str(raw or "").strip()
        if not _valid_raw(raw):
            return ""
        return _canon(pid_by_raw.get(raw, "default"), raw)
    conn = store._connect()
    now = time.time()
    try:
        # groups
        all_raw = set(alias_by_raw) | set(pid_by_raw)
        for raw in all_raw:
            if not raw or not _valid_raw(raw): continue
            gid = gid_of(raw); pid = pid_by_raw.get(raw, "default"); alias = alias_by_raw.get(raw, "")
            try:
                cur_g = conn.execute("SELECT 1 FROM groups WHERE group_id=?", (gid,)).fetchone()
                if cur_g is None:
                    conn.execute("INSERT INTO groups(group_id,alias,enabled,updated_at,platform_id,remote_name,raw_group_id) VALUES(?,?,?,?,?,?,?)",
                                 (gid, alias, 1, _iso(now), pid, alias, raw)); summary["groups"] += 1
                else:
                    conn.execute("UPDATE groups SET raw_group_id=COALESCE(NULLIF(raw_group_id,''),?), platform_id=COALESCE(NULLIF(platform_id,''),?), alias=?, remote_name=CASE WHEN ?<>'' THEN ? ELSE remote_name END WHERE group_id=?", (raw, pid, alias, alias, alias, gid))
            except Exception as exc:
                summary["skipped"].append(f"group:{raw}:{type(exc).__name__}")
        # settings
        old_settings = _jd(old / "mod_settings.json", {}) or {}
        from .settings import GROUP_SCHEMA, validate_group_settings
        for raw, old_cfg in (old_settings.items() if isinstance(old_settings, dict) else []):
            if not isinstance(old_cfg, dict): continue
            gid = gid_of(raw)
            if not gid: continue
            mapped = {}
            for k, v in old_cfg.items():
                nk = _SETTING_RENAME.get(k, k)
                if nk in GROUP_SCHEMA:
                    mapped[nk] = v
            if "max_mute_seconds" in old_cfg and "mute_minutes" in GROUP_SCHEMA and "mute_minutes" not in mapped:
                try: mapped["mute_minutes"] = max(0, int(old_cfg.get("max_mute_seconds") or 0) // 60)
                except Exception: pass
            try: mapped = validate_group_settings(mapped)
            except Exception: pass
            for k, v in (mapped or {}).items():
                cur = conn.execute("SELECT value FROM group_settings WHERE group_id=? AND key=?", (gid, k)).fetchone()
                if cur is None:
                    conn.execute("INSERT OR IGNORE INTO group_settings(group_id,key,value) VALUES(?,?,?)",
                                 (gid, k, json.dumps(v, ensure_ascii=False))); summary["settings"] += 1
        # 旧版多次进/退群文案开关（member_group_prefs.json -> groups 设置 rejoin_copy）
        old_prefs = _jd(old / "member_group_prefs.json", {}) or {}
        for raw, pref in (old_prefs.items() if isinstance(old_prefs, dict) else []):
            if not isinstance(pref, dict) or "rejoin_copy" not in pref: continue
            gid = gid_of(raw)
            if not gid: continue
            cur = conn.execute("SELECT value FROM group_settings WHERE group_id=? AND key=?", (gid, "rejoin_copy")).fetchone()
            if cur is None:
                conn.execute("INSERT OR IGNORE INTO group_settings(group_id,key,value) VALUES(?,?,?)",
                             (gid, "rejoin_copy", json.dumps(bool(pref.get("rejoin_copy")), ensure_ascii=False)))
                summary["settings"] += 1
        # members + stats
        mdata = _jd(old / "members.json", {}) or {}
        mgroups = mdata.get("groups") if isinstance(mdata.get("groups"), dict) else {}
        stats_doc = _jd(old / "member_stats.json", {}) or {}
        sgroups = stats_doc.get("groups") if isinstance(stats_doc.get("groups"), dict) else {}
        for raw, members in mgroups.items():
            if not isinstance(members, dict): continue
            gid = gid_of(raw)
            if not gid: continue
            for uid, m in members.items():
                if not isinstance(m, dict): continue
                uid = str(m.get("openid") or uid)
                st = ((sgroups.get(raw) or {}).get(uid) or {}) if isinstance(sgroups.get(raw), dict) else {}
                role = str(m.get("role") or "").strip() or "member"
                if role in ("owner", "admin", "member"): role = {"owner": "owner", "admin": "admin", "member": "member"}[role]
                else: role = "member"
                vals = (gid, uid, str(m.get("nickname") or ""), str(m.get("group_nickname") or ""), str(m.get("note") or ""), role,
                        int(m.get("msg_count") or 0), str(m.get("status") or "active"), float(m.get("first_seen") or 0),
                        float(m.get("last_seen") or 0), float(m.get("left_at") or 0), int(st.get("join_count") or 0),
                        int(st.get("leave_count") or 0), str(m.get("avatar") or m.get("avatar_url") or ""))
                cur = conn.execute("SELECT msg_count, last_seen, join_count, leave_count FROM members WHERE group_id=? AND openid=?", (gid, uid)).fetchone()
                if cur is None:
                    conn.execute("INSERT INTO members(group_id,openid,username,group_nickname,note,role,msg_count,status,first_seen,last_seen,left_at,join_count,leave_count,avatar) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", vals)
                    summary["members"] += 1
                else:
                    conn.execute("UPDATE members SET msg_count=MAX(msg_count,?), last_seen=MAX(last_seen,?), join_count=MAX(join_count,?), leave_count=MAX(leave_count,?), username=CASE WHEN COALESCE(username,'')='' THEN ? ELSE username END, group_nickname=CASE WHEN COALESCE(group_nickname,'')='' THEN ? ELSE group_nickname END WHERE group_id=? AND openid=?", (vals[6], vals[9], vals[11], vals[12], vals[2], vals[3], gid, uid))
        # admins
        adm = _jd(old / "mod_admins.json", {}) or {}
        for raw, users in ((adm.get("groups") if isinstance(adm.get("groups"), dict) else {}) or {}).items():
            gid = gid_of(raw)
            if not gid: continue
            if isinstance(users, dict):
                for uid, rv in users.items():
                    if not uid: continue
                    role = rv if isinstance(rv, str) and rv else "admin"
                    try:
                        cur = conn.execute("SELECT 1 FROM admins WHERE group_id=? AND user_id=?", (gid, str(uid))).fetchone()
                        if not cur:
                            conn.execute("INSERT OR IGNORE INTO admins(group_id,user_id,role) VALUES(?,?,?)", (gid, str(uid), role)); summary["admins"] += 1
                    except Exception: pass
        # rules
        rules_doc = _jd(old / "mod_rules.json", {}) or {}
        for raw, rules in (rules_doc.items() if isinstance(rules_doc, dict) else []):
            if not isinstance(rules, list): continue
            gid = gid_of(raw)
            if not gid: continue
            try:
                if conn.execute("SELECT COUNT(*) FROM rules WHERE group_id=?", (gid,)).fetchone()[0] > 0:
                    continue
            except Exception: continue
            for r in rules:
                if not isinstance(r, dict): continue
                name = str(r.get("name") or "").strip(); desc = str(r.get("desc") or r.get("description") or "").strip()
                kws = r.get("keywords") if isinstance(r.get("keywords"), list) else []
                content = name + (("：" + desc) if desc else "") + (("（关键词：" + "、".join(str(x) for x in kws) + "）") if kws else "")
                if not content: continue
                sev = str(r.get("severity") or "normal").lower(); sev = {"low": "low", "medium": "medium", "high": "high", "normal": "normal"}.get(sev, "normal")
                try: mins = max(0, int(r.get("seconds") or 0) // 60)
                except Exception: mins = 0
                try:
                    conn.execute("INSERT INTO rules(group_id,content,severity,mute_minutes,enabled,updated_at) VALUES(?,?,?,?,?,?)",
                                 (gid, content, sev, mins, 1 if r.get("enabled", True) else 0, _iso(now))); summary["rules"] += 1
                except Exception: pass
        # templates
        tpl_doc = _jd(old / "mod_templates.json", {}) or {}
        fmt_doc = _jd(old / "msg_formats.json", {}) or {}
        def put_tpl(scope, gid, key, content):
            content = str(content or "")
            if not content.strip(): return
            fmt = fmt_doc.get(key) if isinstance(fmt_doc, dict) else None
            kind = str((fmt or {}).get("type") or ("markdown" if ("# " in content or "**" in content or "`" in content) else "text"))
            img = dict(DEFAULT_IMAGE)
            if isinstance(fmt, dict):
                img.update({"url": fmt.get("url") or "", "width": int(fmt.get("width") or 0), "height": int(fmt.get("height") or 0)})
            try:
                cur = conn.execute("SELECT 1 FROM templates WHERE scope=? AND group_id=? AND key=?", (scope, gid, key)).fetchone()
                if not cur:
                    conn.execute("INSERT INTO templates(scope,group_id,key,type,content,image_json,updated_at) VALUES(?,?,?,?,?,?,?)",
                                 (scope, gid, key, kind, content, json.dumps(img, ensure_ascii=False), _iso(now))); summary["templates"] += 1
            except Exception: pass
        if isinstance(tpl_doc.get("global"), dict):
            for k, v in tpl_doc["global"].items(): put_tpl("global", "", str(k), v)
        for raw, items in (tpl_doc.get("groups") if isinstance(tpl_doc.get("groups"), dict) else {}).items():
            if not isinstance(items, dict): continue
            gid = gid_of(raw)
            if not gid: continue
            for k, v in items.items(): put_tpl("group", gid, str(k), v)
        # verdicts
        vfile = old / "mod_verdicts.jsonl"
        if vfile.exists():
            for line in vfile.read_text(encoding="utf-8", errors="replace").splitlines():
                if not line.strip(): continue
                try: rec = json.loads(line)
                except Exception: continue
                if not isinstance(rec, dict): continue
                raw = str(rec.get("group") or ""); gid = gid_of(raw)
                if not gid: continue
                text = str(rec.get("text") or rec.get("content") or "")
                th = hashlib.sha256(text.encode("utf-8")).hexdigest()
                msg_id = str(rec.get("msg_id") or "")
                try:
                    if msg_id and conn.execute("SELECT 1 FROM verdicts WHERE msg_id=? LIMIT 1", (msg_id,)).fetchone(): continue
                    if not msg_id and conn.execute("SELECT 1 FROM verdicts WHERE group_id=? AND text_hash=? AND user_id=? LIMIT 1", (gid, th, str(rec.get("target") or ""))).fetchone(): continue
                except Exception: continue
                usage = rec.get("usage") if isinstance(rec.get("usage"), dict) else {}
                print_txt = "violation" if rec.get("violation", True) else "clean"
                src = str(rec.get("basis") or "rule")
                try:
                    conn.execute("""INSERT INTO verdicts(ts,group_id,user_id,result,source,matched_json,text_hash,reason,action,admin_note,media_json,content_text,prompt_tokens,completion_tokens,total_tokens,msg_id,reporter,target_name,executed,dry_run,severity,prior_offenses,ban_seconds,skipped_reason,category_code,category_public,confidence,cached_tokens)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (_iso(rec.get("created_at") or rec.get("ts")), gid, str(rec.get("target") or ""), print_txt, src,
                     json.dumps([rec.get("rule_name") or rec.get("match_by") or ""] if (rec.get("rule_name") or rec.get("match_by")) else [], ensure_ascii=False),
                     th, str(rec.get("reason") or ""), str(rec.get("action") or ""), "", json.dumps({"image": int(rec.get("images") or 0)}, ensure_ascii=False), text,
                     int(usage.get("input") or 0), int(usage.get("output") or 0), int(usage.get("total") or 0), msg_id, str(rec.get("reporter") or ""),
                     str(rec.get("target_name") or ""), 1 if rec.get("executed") else 0, 1 if rec.get("dry_run") else 0, str(rec.get("severity") or ""),
                     int(rec.get("prior_offenses") or 0), int(rec.get("ban_seconds") or 0), str(rec.get("skipped_reason") or ""),
                     str(rec.get("category_code") or ""), str(rec.get("category_public") or ""), float(rec.get("confidence") or 0), int(usage.get("cached") or 0)))
                    summary["verdicts"] += 1
                except Exception as exc: summary["skipped"].append(f"verdict:{type(exc).__name__}")
        # appeals
        adoc = _jd(old / "appeals.json", {}) or {}
        items = adoc.get("items") if isinstance(adoc, dict) else []
        for a in (items if isinstance(items, list) else []):
            if not isinstance(a, dict): continue
            gid = gid_of(a.get("group") or "")
            if not gid: continue
            vid = int(a.get("verdict_id") or 0); uid = str(a.get("sender") or a.get("user_id") or "")
            ca = float(a.get("created_at") or now); status = str(a.get("status") or "pending")
            try:
                if conn.execute("SELECT 1 FROM appeals WHERE group_id=? AND user_id=? AND verdict_id=? AND ABS(created_at-?)<2 LIMIT 1", (gid, uid, vid, ca)).fetchone(): continue
                conn.execute("INSERT INTO appeals(group_id,user_id,verdict_id,reason,status,result,resolved_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)", (gid, uid, vid, str(a.get("reason") or ""), status, str(a.get("result") or ""), str(a.get("resolved_by") or ""), ca, float(a.get("updated_at") or ca))); summary["appeals"] += 1
            except Exception: pass
        conn.commit()
        try: conn.close()
        except Exception: pass
        # lexicons dir + state
        lexdir = old / "lexicons"
        if lexdir.is_dir():
            for p in sorted(lexdir.glob("*.json")):
                try:
                    doc = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                    name = str(doc.get("name") or p.stem)
                    if doc.get("match") == "regex" or doc.get("kind") == "regex":
                        kind = "regex"; data = {"patterns": doc.get("patterns") or doc.get("words") or doc.get("entries") or []}
                    else:
                        kind = "keywords"; data = {"words": doc.get("words") or doc.get("entries") or doc.get("keywords") or []}
                    if not store.get_lexicon(name):
                        store.upsert_lexicon(name, data, kind=kind, enabled=bool(doc.get("enabled", True))); summary["lexicons"] += 1
                except Exception as exc: summary["skipped"].append(f"lexicon:{p.name}:{type(exc).__name__}")
        lstate = _jd(old / "lexicon_state.json", {}) or {}
        for name in (lstate.get("enabled") or []):
            try:
                if store.get_lexicon(str(name)): store.set_lexicon_enabled(str(name), True)
            except Exception: pass
        for name in (lstate.get("disabled") or []):
            try:
                if store.get_lexicon(str(name)): store.set_lexicon_enabled(str(name), False)
            except Exception: pass
        # copy evidence/logs preserving old folder names
        for src_sub, dst_sub, key in (("image_evidence", "evidence/v1_legacy", "evidence_files"),):
            srcd = old / src_sub
            if srcd.is_dir():
                dstd = v2_data_dir / dst_sub; dstd.mkdir(parents=True, exist_ok=True)
                for f in srcd.rglob("*"):
                    if f.is_file():
                        rel = f.relative_to(srcd); target = dstd / rel; target.parent.mkdir(parents=True, exist_ok=True)
                        if not target.exists():
                            shutil.copy2(f, target); summary[key] += 1
        logsd = v2_data_dir / "logs" / "v1_legacy"; logsd.mkdir(parents=True, exist_ok=True)
        for f in old.glob("*.log"):
            target = logsd / f.name
            if not target.exists():
                try: shutil.copy2(f, target); summary["log_files"] += 1
                except Exception: pass
    finally:
        try: conn.close()
        except Exception: pass
    return summary


# ---------- 上传旧版备份 / 数据文件（前端「数据文件」页使用）----------
MAX_UPLOAD_BYTES = 80 * 1024 * 1024
MAX_ZIP_FILES = 3000
_KNOWN_NAMES = {"mod_settings.json", "mod_templates.json", "mod_rules.json", "mod_verdicts.jsonl",
                "known_groups.json", "members.json", "mod_group_meta.json", "appeals.json",
                "mod_admins.json", "member_stats.json", "msg_formats.json", "lexicon_state.json"}


def _safe_rel(name: str) -> str:
    raw = str(name or "").replace("\\", "/").strip().lstrip("/")
    parts = [p for p in raw.split("/") if p not in ("", ".", "..")]
    return "/".join(parts)


def _find_upload_root(base: Path) -> Path | None:
    """在上传解压目录中寻找包含旧版数据文件的根目录（兼容套了一层 astrbot_plugin_qq_group_manager/）。"""
    best = None
    for d in [base] + sorted([x for x in base.rglob("*") if x.is_dir()], key=lambda x: len(x.parts)):
        if len(d.relative_to(base).parts) > 4:
            continue
        try:
            names = {f.name for f in d.iterdir() if f.is_file()}
        except Exception:
            continue
        if names & _KNOWN_NAMES:
            if best is None or len(d.parts) < len(best.parts):
                best = d
    return best


def stage_uploaded_files(files: list) -> tuple[Path, Path, int, int]:
    """把前端上传的 zip/JSON/JSONL 写入临时目录；返回 (临时根, 数据根, 文件数, 总字节)。"""
    import io, tempfile, zipfile
    td = Path(tempfile.mkdtemp(prefix="qgm_v1_upload_"))
    total = 0; nfiles = 0
    try:
        for item in (files or []):
            if not isinstance(item, dict): continue
            name = str(item.get("name") or "").replace("\\", "/")
            b64 = str(item.get("data") or "")
            if b64.startswith("data:") and "," in b64: b64 = b64.split(",", 1)[1]
            try: raw = base64.b64decode(b64)
            except Exception: raise ValueError(f"文件 {name} 不是有效的 base64 数据")
            total += len(raw)
            if total > MAX_UPLOAD_BYTES:
                raise ValueError(f"上传内容过大（上限 {MAX_UPLOAD_BYTES // 1024 // 1024} MB）")
            if name.lower().endswith(".zip"):
                try: zf = zipfile.ZipFile(io.BytesIO(raw))
                except Exception: raise ValueError(f"压缩包 {name} 无法解析")
                infos = [i for i in zf.infolist() if not i.is_dir() and not i.filename.startswith("__MACOSX")]
                if len(infos) > MAX_ZIP_FILES: raise ValueError("压缩包内文件数量过多")
                for info in infos:
                    rel = _safe_rel(info.filename)
                    if not rel: continue
                    target = (td / rel).resolve()
                    try: target.relative_to(td.resolve())
                    except Exception: continue
                    data = zf.read(info)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data); nfiles += 1
            else:
                rel = _safe_rel(name)
                if not rel:
                    rel = "uploaded.bin"
                target = (td / rel).resolve()
                try: target.relative_to(td.resolve())
                except Exception: continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw); nfiles += 1
        root = _find_upload_root(td)
        if root is None:
            raise ValueError("未识别到旧版 1.x 数据文件（需要 mod_settings.json / known_groups.json / members.json / mod_templates.json / mod_verdicts.jsonl 等）")
        return td, root, nfiles, total
    except Exception:
        try: shutil.rmtree(td, ignore_errors=True)
        except Exception: pass
        raise


def import_v1_upload(store, v2_data_dir, files: list) -> dict:
    """处理前端上传的旧版数据/备份 zip：自动解压识别并映射导入 2.0（只补缺失，不覆盖）。"""
    td, root, nfiles, nbytes = stage_uploaded_files(files)
    try:
        summary = migrate_v1_data(store, Path(v2_data_dir), root)
        summary["uploaded_files"] = nfiles
        summary["uploaded_bytes"] = nbytes
        summary["source"] = "upload"
        return summary
    finally:
        try: shutil.rmtree(td, ignore_errors=True)
        except Exception: pass


def repair_v1_group_metadata(store, old_dir: Path | None) -> int:
    """修正历史迁移产生的错误群名/伪群名（用 mod_group_meta 的 name 覆盖 default/平台名/不存在名）。"""
    if not old_dir: return 0
    old = Path(old_dir)
    meta = _jd(old / "mod_group_meta.json", {}) or {}
    groups = meta.get("groups") if isinstance(meta.get("groups"), dict) else {}
    fixed = 0
    conn = store._connect()
    try:
        for raw, info in groups.items():
            if not isinstance(info, dict) or not re.match(r"^[0-9A-Fa-f]{16,64}$", str(raw or "")): continue
            name = str(info.get("name") or "").strip()
            state = str(info.get("name_state") or "ok").lower()
            if not name or state not in ("ok", "") or name.lower() == "default" or re.match(r"^[0-9A-Fa-f]{32}$", name): continue
            rows = conn.execute("SELECT group_id, alias FROM groups WHERE raw_group_id=?", (str(raw),)).fetchall()
            for gid, cur_alias in rows:
                if not cur_alias or cur_alias in ("default",) or cur_alias == gid.split("::", 1)[0] or cur_alias.lower().startswith("qq_official"):
                    conn.execute("UPDATE groups SET alias=?, remote_name=? WHERE group_id=?", (name, name, gid)); fixed += 1
        conn.commit()
    finally:
        try: conn.close()
        except Exception: pass
    return fixed
