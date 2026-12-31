"""Pure moderation pipeline core for QGM 2.0."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from functools import lru_cache
from dataclasses import dataclass, field
from typing import Any

from .cache import TTLCache

_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff"), None)


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text or "")).translate(_ZERO_WIDTH)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text


@lru_cache(maxsize=100000)
def normalize_term(text: str) -> str:
    """Cached normalization for lexicon keywords (repeated across messages)."""
    return normalize_text(text)


def text_fingerprint(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode("utf-8", "ignore")).hexdigest()


@dataclass
class Decision:
    """类 Decision：moderation 模块的数据/业务对象。"""
    result: str = "normal"  # normal | violation | needs_model
    source: str = "none"    # cache | keyword | model_required
    matched: list[str] = field(default_factory=list)
    reason: str = ""
    cache_hit: bool = False
    normalized_hash: str = ""


class ModerationEngine:
    """No AstrBot dependency; pure logic testable on Python 3.12 stdlib."""

    def __init__(self, cache: TTLCache | None = None):
        self.cache = cache or TTLCache(maxsize=5000, ttl=7 * 24 * 3600)

    def cache_key(self, group_id: str, text: str, *, image_key: str = "",
                  context_key: str = "", rules_version: str = "") -> str:
        raw = "\n".join([str(group_id), text_fingerprint(text), image_key, context_key, rules_version])
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def evaluate(self, group_id: str, text: str, keywords: list[str] | None = None, *,
                 patterns: list[str] | None = None,
                 image_key: str = "", context_key: str = "", rules_version: str = "",
                 enable_keyword: bool = True, enable_model: bool = True) -> dict[str, Any]:
        norm = normalize_text(text)
        digest = text_fingerprint(text)
        if not norm:
            return {"result": "normal", "source": "empty", "matched": [], "reason": "", "cache_hit": False, "normalized_hash": digest}
        pat_sig = hashlib.sha1("|".join(patterns or []).encode("utf-8", "ignore")).hexdigest()[:8]
        effective_rules = f"{rules_version}|kw={int(bool(enable_keyword))}|p={pat_sig}|m={int(bool(enable_model))}"
        key = self.cache_key(group_id, text, image_key=image_key, context_key=context_key, rules_version=effective_rules)
        hit = self.cache.get(key)
        if hit is not None:
            out = dict(hit); out["cache_hit"] = True; return out
        matched = []
        if enable_keyword:
            for kw in keywords or []:
                nk = normalize_term(kw)
                if nk and nk in norm:
                    matched.append(kw)
            if not matched and patterns:
                sample = str(text or "")[:4000]
                for pat in patterns[:200]:
                    p = str(pat or "").strip()
                    if not p or len(p) > 200:
                        continue
                    if re.search(r"\((?:[^()\\]|\\.)*[*+}]\s*\)\s*[*+{]", p):
                        continue
                    try:
                        if re.search(p, sample, re.I | re.M):
                            matched.append("re:" + p)
                    except re.error:
                        continue
        if matched:
            out = {"result": "violation", "source": "keyword", "matched": matched,
                   "reason": "keyword_hit", "cache_hit": False, "normalized_hash": digest}
            self.cache.set(key, dict(out))
            return out
        if enable_model:
            return {"result": "needs_model", "source": "model_required", "matched": [],
                    "reason": "", "cache_hit": False, "normalized_hash": digest}
        out = {"result": "normal", "source": "keyword", "matched": [], "reason": "no_hit",
               "cache_hit": False, "normalized_hash": digest}
        self.cache.set(key, dict(out))
        return out
