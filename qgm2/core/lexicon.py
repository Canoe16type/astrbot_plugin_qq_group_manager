"""Global lexicon library and per-group keyword/regex resolution."""
from __future__ import annotations

import json
import re
from pathlib import Path

_RE_PREFIX = re.compile(r"^(re|regex|正则)\s*[:：]\s*(.+)$", re.I | re.S)
_LIT_PREFIX = re.compile(r"^(lit|literal|词|字面量)\s*[:：]\s*(.+)$", re.I | re.S)
_MAX_WORDS = 200000


def _dedupe(items: list[str], limit: int = 100) -> list[str]:
    out, seen = [], set()
    for x in items:
        s = str(x or "").strip()[:limit]
        if s and s not in seen:
            seen.add(s); out.append(s)
            if len(out) >= _MAX_WORDS:
                break
    return out


def _flatten_doc_items(doc: dict) -> list[str]:
    items: list[str] = []

    def add(val):
        if isinstance(val, str):
            items.append(val)
        elif isinstance(val, list):
            for x in val:
                if isinstance(x, str):
                    items.append(x)
                elif isinstance(x, dict):
                    for kk in ("pattern", "word", "text", "value"):
                        if x.get(kk):
                            items.append(str(x[kk])); break
        elif isinstance(val, dict):
            for x in val.values():
                add(x)

    if doc.get("categories") is not None:
        add(doc.get("categories"))
    if not items:
        for key in ("words", "patterns", "regexes", "rules", "items"):
            if doc.get(key) is not None:
                add(doc.get(key))
    return items


def parse_lexicon_document(doc, fallback_name: str = "", *, default_enabled: bool = True, source: str = "legacy") -> dict:
    """Parse both 2.0 simple docs and 1.20 lexicon JSON files.

    1.20 files look like {"name": ..., "match": "literal|regex",
    "default_enabled": bool, "categories": {"ad": ["...", ...]}}.
    Returns {"name", "kind", "enabled", "data": {"words", "patterns", ...}}.
    """
    if isinstance(doc, list):
        doc = {"words": doc}
    if not isinstance(doc, dict):
        raise ValueError("词库 JSON 必须是对象或列表")
    mode = str(doc.get("match") or doc.get("match_mode") or "auto").strip().lower()
    regex_mode = mode in {"regex", "正则"}
    raw_items = _flatten_doc_items(doc)
    words: list[str] = []
    patterns: list[str] = []
    for raw in raw_items:
        s = str(raw or "").strip()
        if not s:
            continue
        m = _RE_PREFIX.match(s)
        if m:
            patterns.append(m.group(2).strip()); continue
        m = _LIT_PREFIX.match(s)
        if m:
            words.append(m.group(1).strip()); continue
        if regex_mode:
            patterns.append(s)
        else:
            words.append(s)
    words = _dedupe(words, 100)
    patterns = _dedupe(patterns, 200)
    if not words and not patterns:
        raise ValueError("没有解析到任何词条或正则")
    name = str(doc.get("name") or fallback_name or "未命名词库").strip()[:100]
    enabled = bool(doc.get("default_enabled", doc.get("enabled", default_enabled)))
    description = str(doc.get("description") or "")[:500]
    data = {"words": words, "patterns": patterns, "description": description, "source": source}
    for extra in ("category", "author", "version", "license"):
        if doc.get(extra):
            data[extra] = str(doc.get(extra))[:120]
    kind = "regex" if (patterns and not words) else ("mixed" if (patterns and words) else "keywords")
    return {"name": name, "kind": kind, "enabled": enabled, "data": data}


def seed_builtin_lexicons(store, lex_dir: Path) -> int:
    """Import bundled lexicon JSON files into SQLite once (never overwrite user edits)."""
    lex_dir = Path(lex_dir)
    if not lex_dir.is_dir():
        return 0
    imported = 0
    for fp in sorted(lex_dir.glob("*.json")):
        if fp.is_symlink():
            continue
        try:
            doc = json.loads(fp.read_text(encoding="utf-8"))
            row = parse_lexicon_document(doc, fp.stem, default_enabled=True, source="builtin")
        except Exception:
            continue
        if store.get_lexicon(row["name"]) is not None:
            continue
        store.upsert_lexicon(row["name"], row["data"], row["kind"], row["enabled"])
        imported += 1
    return imported


def canonical_lexicon_json(row: dict) -> dict:
    """Export format: can be re-imported by both 2.0 and 1.20-style importers."""
    data = (row or {}).get("data") or {}
    return {
        "name": str(row.get("name") or ""),
        "kind": str(row.get("kind") or "keywords"),
        "description": str(data.get("description") or ""),
        "default_enabled": bool(row.get("enabled", True)),
        "enabled": bool(row.get("enabled", True)),
        "words": list(data.get("words") or []),
        "patterns": list(data.get("patterns") or []),
        "version": "2.0",
    }


def lexicon_item_count(row: dict) -> int:
    data = (row or {}).get("data") or {}
    return len(data.get("words") or []) + len(data.get("patterns") or [])


class LexiconService:
    """类 LexiconService：lexicon 模块的数据/业务对象。"""
    def __init__(self, store):
        self.store = store
        self._cache: dict[str, dict] = {}

    def invalidate(self, group_id: str | None = None) -> None:
        if group_id is None:
            self._cache.clear()
        else:
            self._cache.pop(str(group_id), None)

    def list(self):
        return self.store.list_lexicons(include_entries=True)

    def upsert_keywords(self, name: str, words: list[str], enabled: bool = True):
        cleaned = _dedupe([str(w or "").strip() for w in words], 100)
        old = self.store.get_lexicon(name) or {}
        old_data = old.get("data") or {}
        data = {"words": cleaned, "patterns": list(old_data.get("patterns") or []),
                "description": old_data.get("description", ""), "source": old_data.get("source", "manual")}
        kind = "mixed" if data["patterns"] and cleaned else ("regex" if data["patterns"] else "keywords")
        row = self.store.upsert_lexicon(name, data, kind, enabled)
        self.invalidate()
        return row

    def import_document(self, doc, fallback_name: str = "", *, source: str = "legacy") -> dict:
        row = parse_lexicon_document(doc, fallback_name, source=source)
        saved = self.store.upsert_lexicon(row["name"], row["data"], row["kind"], row["enabled"])
        self.invalidate()
        return saved

    def delete(self, name: str) -> bool:
        ok = self.store.delete_lexicon(name)
        if ok:
            self.invalidate()
        return ok

    def _entries_for_group(self, group_id: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
        cfg = self.store.all_group_settings(group_id)
        raw_names = cfg.get("enabled_lexicons")
        names = tuple(str(x) for x in raw_names) if isinstance(raw_names, list) and raw_names else ()
        sig = (self.store.lexicon_rev(), names)
        cached = self._cache.get(group_id)
        if cached and cached.get("sig") == sig:
            return cached["words"], cached["patterns"]
        words, patterns = self.store.lexicon_entries_for_names(list(names) if names else None)
        self._cache[group_id] = {"sig": sig, "words": tuple(words), "patterns": tuple(patterns)}
        if len(self._cache) > 500:
            self._cache.clear()
        return tuple(words), tuple(patterns)

    def keywords_for_group(self, group_id: str) -> list[str]:
        return list(self._entries_for_group(group_id)[0])

    def patterns_for_group(self, group_id: str) -> list[str]:
        return list(self._entries_for_group(group_id)[1])
