"""审核附件文本提取：只处理明确允许的文本型文件，失败不影响文字审核。"""
from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
import httpx
import time

from .media import is_safe_media_url

def _local_ok(host, path: str) -> bool:
    try:
        p = Path(path).resolve()
        roots = [Path(tempfile.gettempdir()).resolve()]
        try:
            pd = Path(host._plugin_data_dir()).resolve()
            roots.extend([pd.parent, pd.parent.parent / "temp"])
        except Exception:  # noqa: BLE001  # silent-cleanup
            pass
        return any(p == r or r in p.parents for r in roots)
    except Exception:  # noqa: BLE001  # silent-cleanup
        return False

_TEXT_EXT = (".txt", ".md", ".json", ".csv", ".log", ".docx", ".xlsx")


def _parse_bytes(data: bytes, lower: str, max_pages: int) -> str:
    if lower.endswith((".txt", ".md", ".json", ".csv", ".log")):
        return data.decode("utf-8", "ignore")
    import io, zipfile, xml.etree.ElementTree as ET
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = z.infolist()
        if len(infos) > 200 or sum(i.file_size for i in infos) > 50 * 1024 * 1024:
            raise ValueError("office file too large after decompress")
        def _read_xml(name):
            raw = z.read(name)
            if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
                raise ValueError("xml entity declaration rejected")
            return ET.fromstring(raw)
        if lower.endswith(".docx"):
            root = _read_xml("word/document.xml")
            parts = []
            for p in root.iter():
                if p.tag.endswith("}p") or p.tag == "p":
                    txt = "".join(t.text or "" for t in p.iter() if t.tag.endswith("}t") or t.tag == "t")
                    if txt: parts.append(txt)
            return "\n".join(parts)
        if lower.endswith(".xlsx"):
            shared = []
            if "xl/sharedStrings.xml" in z.namelist():
                r = _read_xml("xl/sharedStrings.xml")
                for si in r:
                    if si.tag.endswith("}si"):
                        shared.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")))
            lines, cells = [], 0
            for name in sorted(z.namelist()):
                if not (name.startswith("xl/worksheets/sheet") and name.endswith(".xml")):
                    continue
                r = _read_xml(name)
                for row in r.iter():
                    if not row.tag.endswith("}row"):
                        continue
                    vals = []
                    for c in row:
                        if not c.tag.endswith("}c"):
                            continue
                        ctype = str(c.attrib.get("t", ""))
                        v = next((x.text or "" for x in c if x.tag.endswith("}v")), "")
                        if ctype == "s":
                            try: v = shared[int(v)]
                            except Exception:  # noqa: BLE001  # silent-cleanup
                                pass
                        elif ctype == "inlineStr":
                            v = "".join(t.text or "" for t in c.iter() if t.tag.endswith("}t"))
                        vals.append(v)
                        cells += 1
                    if vals: lines.append("\t".join(vals))
                    if len(lines) >= 2000 or cells >= 50000:
                        return "\n".join(lines)
            return "\n".join(lines)
    return ""



async def extract_files(host, files: list[dict], max_mb: int = 5, max_pages: int = 20, group: str = "") -> list[dict]:
    out = []
    cap = max(1, int(max_mb)) * 1024 * 1024
    for f in (files or [])[:3]:
        url, name = str(f.get("url") or ""), str(f.get("name") or "file")
        if url.startswith("file://"): url = url[7:]
        _local = bool(url) and not url.startswith(("http://", "https://", "//"))
        if not url or (not _local and not is_safe_media_url(url, resolve_dns=True)) or (_local and (not Path(url).is_file() or not _local_ok(host, url))):
            host.logger.warning(f"{host._ctx('', group, '')}[审核][文件] {name} status=unsafe")
            out.append({"name": name, "status": "unsafe"}); continue
        lower = name.lower()
        if not lower.endswith(_TEXT_EXT):
            host.logger.info(f"{host._ctx('', group, '')}[审核][文件] {name} status=unsupported_type")
            out.append({"name": name, "status": "unsupported_type"}); continue
        try:
            t0 = time.perf_counter()
            if _local:
                data = bytearray(await asyncio.to_thread(Path(url).read_bytes))
                if len(data) > cap: data = bytearray()
            else:
                async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=5), follow_redirects=False) as c:
                    async with c.stream("GET", url) as r:
                        if r.status_code != 200:
                            out.append({"name": name, "status": "download_failed"}); continue
                        data = bytearray()
                        async for chunk in r.aiter_bytes(64 * 1024):
                            data.extend(chunk)
                            if len(data) > cap:
                                data = bytearray(); break
            if not data:
                host.logger.info(f"{host._ctx('', group, '')}[审核][文件] {name} status=too_large")
                out.append({"name": name, "status": "too_large"}); continue
            text = await asyncio.wait_for(asyncio.to_thread(_parse_bytes, bytes(data), lower, max_pages), timeout=20)
            text = " ".join(text.split())[:8000]
            out.append({"name": name, "status": "parsed", "chars": len(text), "text": text})
            host.logger.info(f"{host._ctx('', group, '')}[审核][文件] {name} status=parsed chars={len(text)} ms={int((time.perf_counter()-t0)*1000)}")
        except Exception as e:  # noqa: BLE001  # silent-cleanup
            host.logger.warning(f"{host._ctx('', group, '')}[审核][文件] {name} status=failed {type(e).__name__}")
            out.append({"name": name, "status": "failed"})
    return out


async def _extract_voices_locked(host, voices: list[dict], event, max_seconds: int = 60, group: str = "") -> list[dict]:
    out = []
    seen_audio = set()
    for v in (voices or [])[:2]:
        url = str(v.get("url") or "")
        dur = int(v.get("duration") or 0)
        from pathlib import Path
        if url.startswith("file://"):
            url = url[7:]
        local = bool(url) and not url.startswith(("http://", "https://", "//")) and Path(url).is_file() and _local_ok(host, url)
        if local:
            import hashlib
            try:
                _key = hashlib.sha256(await asyncio.to_thread(Path(url).read_bytes)).hexdigest()
            except Exception:  # noqa: BLE001  # silent-cleanup
                _key = str(Path(url).resolve())
        else:
            _key = url.split("?", 1)[0]
        if _key in seen_audio:
            host.logger.info(f"{host._ctx('', group, '')}[审核][语音] status=duplicate skipped")
            continue
        seen_audio.add(_key)
        _cache = getattr(host, "_stt_transcript_cache", None)
        if _cache is None:
            _cache = {}; host._stt_transcript_cache = _cache
        import time as _time
        _hit = _cache.get(_key)
        if _hit and _time.time() - _hit[0] < 600:
            host.logger.info(f"{host._ctx('', group, '')}[审核][语音] status=cached_transcribed chars={len(_hit[1])}")
            out.append({"status": "transcribed", "chars": len(_hit[1]), "text": _hit[1]}); continue
        if not url or (not local and not is_safe_media_url(url, resolve_dns=True)):
            host.logger.warning(f"{host._ctx('', group, '')}[审核][语音] status=unsafe local={local}")
            out.append({"status": "unsafe"}); continue
        if dur and dur > max(1, int(max_seconds)):
            host.logger.info(f"{host._ctx('', group, '')}[审核][语音] status=too_long duration={dur}")
            out.append({"status": "too_long", "duration": dur}); continue
        try:
            pid = host._stt_provider_id()
            prov = None
            if pid:
                for p in host.context.get_all_stt_providers():
                    _cfg = getattr(p, "provider_config", {}) or {}
                    if str(getattr(p.meta(), "id", "")) == pid or str(_cfg.get("id", "")) == pid:
                        prov = p; break
            if prov is None:
                prov = await host.context.get_using_stt_provider_async(getattr(event, "unified_msg_origin", ""))
            if prov is None:
                host.logger.warning(f"{host._ctx('', group, '')}[审核][语音] status=no_stt")
                out.append({"status": "no_stt"}); continue
            stt_url = url if url.startswith(("http://", "https://", "//")) else Path(url).resolve().as_uri()
            text = str(await asyncio.wait_for(prov.get_text(stt_url), timeout=30) or "").strip()[:8000]
            import re as _re
            _meaningful = _re.sub(r"[\s\W_]+", "", text, flags=_re.UNICODE)
            if not _meaningful:
                host.logger.info(f"{host._ctx(event.get_platform_id(), getattr(event, 'get_group_id', lambda: '')(), '')}[审核][语音] status=empty provider={getattr(prov.meta(),'id','')}")
                out.append({"status": "empty"})
                continue
            _cache[_key] = (_time.time(), text)
            out.append({"status": "transcribed", "chars": len(text), "text": text})
            host.logger.info(f"{host._ctx(event.get_platform_id(), getattr(event, 'get_group_id', lambda: '')(), '')}[审核][语音] status=transcribed chars={len(text)} provider={getattr(prov.meta(),'id','')}")
        except Exception as e:  # noqa: BLE001  # silent-cleanup
            host.logger.warning(f"{host._ctx('', group, '')}[审核][语音] status=failed {type(e).__name__}")
            out.append({"status": "failed"})
    return out


async def extract_voices(host, voices, event, max_seconds=60, group=""):
    lock = getattr(host, "_stt_lock", None)
    if lock is None:
        lock = asyncio.Lock(); host._stt_lock = lock
    async with lock:
        return await _extract_voices_locked(host, voices, event, max_seconds, group)
