"""Standard-library text extraction for supported file types."""
from __future__ import annotations
import io, zipfile, re, xml.etree.ElementTree as ET

TEXT_EXTS = (".txt", ".md", ".json", ".csv", ".log")


def _xml(z, name):
    raw = z.read(name)
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("xml entity declaration rejected")
    return ET.fromstring(raw)


def _looks_like_text(data: bytes) -> str | None:
    """无扩展名/未知扩展名时按内容嗅探纯文本：UTF-8 可解码且控制字符很少。"""
    if not data or b"\x00" in data[:2048]:
        return None
    try:
        text = data.decode("utf-8")
    except Exception:
        return None
    if not text.strip():
        return None
    ctrl = sum(1 for ch in text if ord(ch) < 32 and ch not in "\r\n\t")
    if ctrl > max(2, len(text) // 50):
        return None
    return text[:20000]


def extract_file_text(filename: str, data: bytes, max_bytes: int = 5 * 1024 * 1024) -> str:
    if len(data) > max_bytes:
        raise ValueError("file too large")
    name = str(filename or "").lower()
    if name.endswith(TEXT_EXTS):
        return data.decode("utf-8", "ignore")[:20000]
    if name.endswith((".txt", ".md", ".json", ".csv", ".log", ".xml", ".html", ".htm", ".yaml", ".yml", ".ini", ".conf")):
        return data.decode("utf-8", "ignore")[:20000]
    # 无/未知扩展名但内容是 ZIP：按 docx / xlsx 内部结构判断
    if data[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as _z:
                _names = set(_z.namelist())
            if "word/document.xml" in _names: name = "uploaded.docx"
            elif "xl/workbook.xml" in _names: name = "uploaded.xlsx"
        except Exception:
            pass
    if name.endswith(".docx"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if len(z.infolist()) > 200: raise ValueError("too many zip entries")
            if sum(i.file_size for i in z.infolist()) > 50 * 1024 * 1024: raise ValueError("zip too large")
            root = _xml(z, "word/document.xml")
        return "".join(root.itertext())[:20000]
    if name.endswith(".xlsx"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if len(z.infolist()) > 200: raise ValueError("too many zip entries")
            if sum(i.file_size for i in z.infolist()) > 50 * 1024 * 1024: raise ValueError("zip too large")
            shared = []
            if "xl/sharedStrings.xml" in z.namelist():
                r = _xml(z, "xl/sharedStrings.xml")
                shared = ["".join(t.itertext()) for t in r.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}si")]
            parts = []
            for n in z.namelist():
                if n.startswith("xl/worksheets/") and n.endswith(".xml"):
                    r = _xml(z, n)
                    parts.extend(t.text for t in r.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t") if t.text)
            return (" ".join(shared + parts))[:20000]
    # 无扩展名（例如 QQ 引用文件 URL 里的哈希文件名）时按内容嗅探纯文本
    if "." not in name:
        _txt = _looks_like_text(data)
        if _txt is not None:
            return _txt
    raise ValueError("unsupported file type")
