"""Keyword-layer variant detection (keyword dimension enhancement).

Ports the core 1.20 idea with zero third-party dependencies:
- separator: "加·微·信" / "加 微 信" (inserted punctuation/spaces)
- confusable: visually similar characters (data/variant_confusables.json)
- pinyin: homophones via data/pinyin_map.json (optional fuzzy edit distance)
- abbr: pinyin initials like "jwx" -> 加微信

This module only produces suspicious keyword-layer hits. Callers decide how to
punish; when used by the moderation pipeline it is an opt-in group setting.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_TOKEN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]|[0-9a-z]+")
_STRIP = re.compile(r"[^0-9a-z\u3400-\u4dbf\u4e00-\u9fff]+")
_STOP_ABBR = {"ok", "gg", "nb", "hi", "no", "up", "go", "so", "we", "us", "it", "is", "to", "of", "in", "on", "at", "by", "or", "an", "as", "be", "do", "if", "my", "me", "ya"}


def _norm(t: str) -> str:
    return unicodedata.normalize("NFKC", str(t or "")).translate(
        {0x200b: "", 0x200c: "", 0x200d: "", 0xfeff: ""}).lower()


class VariantMatcher:
    """类 VariantMatcher：variant 模块的数据/业务对象。"""
    _instance = None

    def __init__(self, data_dir: Path | None = None):
        root = Path(data_dir) if data_dir else Path(__file__).resolve().parents[2] / "data"
        self._py: dict[str, tuple[str, ...]] = {}
        self._cf: dict[str, str] = {}
        self._loaded = False
        try:
            doc = json.loads((root / "pinyin_map.json").read_text(encoding="utf-8"))
            self._py = {k: tuple(str(v).split("|")) for k, v in (doc.get("chars") or {}).items() if v}
        except Exception:
            self._py = {}
        try:
            doc = json.loads((root / "variant_confusables.json").read_text(encoding="utf-8"))
            parent: dict[str, str] = {}
            def find(x):
                parent.setdefault(x, x)
                while parent[x] != x:
                    parent[x] = parent[parent[x]]; x = parent[x]
                return x
            for group in doc.get("groups") or []:
                chars = [str(c).strip() for c in group if str(c).strip()]
                for c in chars[1:]:
                    ra, rb = find(chars[0]), find(c)
                    if ra != rb:
                        parent[rb] = ra
            self._cf = {c: find(c) for c in parent}
        except Exception:
            self._cf = {}
        self._loaded = True
        self._sig = ""
        self._words: list[dict] = []

    @classmethod
    def shared(cls) -> "VariantMatcher":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _prepare(self, words: list[str], min_chars: int):
        sig = f"{len(words)}:{min_chars}:" + "|".join(sorted(set(words))[:4000])
        if sig == self._sig:
            return self._words
        entries = []
        for raw in words:
            w = _norm(str(raw or "").strip())
            if not w:
                continue
            compact = _STRIP.sub("", w)
            if len(compact) < 2:
                continue
            item = {"compact": compact, "canon": "".join(self._cf.get(c, c) for c in compact),
                    "py": None, "abbr": "", "full": ""}
            if len(compact) >= min_chars and all(_CJK.match(c) for c in compact) and self._py:
                syl = []
                ok = True
                for ch in compact:
                    cand = self._py.get(ch)
                    if not cand:
                        ok = False; break
                    syl.append(cand)
                if ok:
                    item["py"] = tuple(syl)
                    item["abbr"] = "".join(x[0][0] for x in syl)
                    item["full"] = "".join(x[0] for x in syl)
            entries.append(item)
        self._sig = sig; self._words = entries
        return entries

    def scan(self, text: str, words: list[str], *, confusable: bool = True, abbr: bool = True,
             min_chars: int = 3, fuzzy: bool = False, limit: int = 3) -> list[dict]:
        if not text or not words:
            return []
        raw = _norm(text)[:800]
        compact = _STRIP.sub("", raw)
        if len(compact) < 2:
            return []
        entries = self._prepare(words, min_chars)
        hits: list[dict] = []
        seen = set()

        def add(method: str, strength: str):
            if method in seen:
                return False
            seen.add(method)
            hits.append({"method": method, "strength": strength})
            return len(hits) >= limit

        canon_text = "".join(self._cf.get(c, c) for c in compact) if confusable and self._cf else ""
        for entry in entries:
            if entry["compact"] in compact and add("separator", "medium"):
                break
            if confusable and canon_text and len(entry["canon"]) >= 2 and entry["canon"] in canon_text and add("confusable", "medium"):
                break
        if hits:
            return hits

        # pinyin / initials use token sequence (CJK chars and latin runs)
        toks = _TOKEN.findall(compact)
        if len(toks) >= 2 and self._py:
            py_tokens: list[tuple[str, ...] | None] = []
            for tok in toks:
                if len(tok) == 1 and _CJK.match(tok):
                    py_tokens.append(self._py.get(tok))
                else:
                    py_tokens.append((tok,))
            for entry in entries:
                if not entry["py"]:
                    continue
                kw = entry["py"]; L = len(kw)
                if L > len(py_tokens):
                    continue
                for start in range(0, len(py_tokens) - L + 1):
                    seg = py_tokens[start:start + L]
                    if any(x is None for x in seg):
                        continue
                    edits = 0
                    ok = True
                    for a, b in zip(kw, seg):
                        if not (set(a) & set(b)):
                            if fuzzy and L >= 3:
                                edits += 1
                                if edits > 1:
                                    ok = False; break
                            else:
                                ok = False; break
                    if ok:
                        if add("pinyin" + ("_fuzzy" if edits else ""), "medium" if edits else "high"):
                            return hits
                        break
        if abbr and len(compact) >= 3:
            letters = "".join(ch for ch in compact if ch.isascii() and ch.isalpha()) or compact
            for entry in entries:
                ab = entry.get("abbr") or ""
                if len(ab) >= 3 and ab not in _STOP_ABBR and ab in compact and add("abbr", "low"):
                    break
        return hits
