"""Minimal real moderation pipeline for QGM 2.0."""
from __future__ import annotations

from .moderation import ModerationEngine


def _should_record(cfg: dict, result: str) -> bool:
    return result == "violation" or (result == "normal" and bool(cfg.get("store_normal_verdicts", False)))


def _keywords(value) -> list[str]:
    if isinstance(value, list):
        return [str(x) for x in value if str(x).strip()]
    if isinstance(value, str):
        return [x.strip() for x in value.replace("，", ",").replace("\n", ",").split(",") if x.strip()]
    return []


class ModerationPipeline:
    """类 ModerationPipeline：pipeline 模块的数据/业务对象。"""
    def __init__(self, store, engine: ModerationEngine | None = None, model_caller=None):
        self.store = store
        self.engine = engine or ModerationEngine()
        self.model_caller = model_caller

    def _log_msg(self, level: str, message: str, group_id: str = "", op: str = "evaluate", result: str = "-") -> None:
        fn = getattr(self, "log_fn", None)
        if callable(fn):
            try:
                from .scope import split_scope
                bot, raw = split_scope(group_id) if group_id else ("-", "-")
                fn(level, "pipeline", message, bot=bot or "-", group=raw or "-", op=op, result=result)
            except Exception:
                try: fn(level, "pipeline", message)
                except Exception: pass

    def _regex_patterns(self, group_id: str, cfg: dict) -> list[str]:
        svc = getattr(self, "lexicons", None)
        if svc is not None:
            try:
                return svc.patterns_for_group(group_id)
            except Exception:
                pass
        enabled_names = cfg.get("enabled_lexicons")
        out: list[str] = []
        try:
            rows = self.store.list_lexicons()
        except Exception:
            return out
        for lex in rows:
            if not lex.get("enabled", True):
                continue
            if isinstance(enabled_names, list) and enabled_names and lex.get("name") not in enabled_names:
                continue
            data = lex.get("data") or {}
            for pat in (data.get("patterns") or []):
                if str(pat).strip():
                    out.append(str(pat))
        return out

    def _variant_hits(self, text: str, keywords: list[str], cfg: dict) -> list[dict]:
        try:
            from .variant import VariantMatcher
            return VariantMatcher.shared().scan(
                text, keywords,
                confusable=bool(cfg.get("variant_confusable", True)),
                abbr=bool(cfg.get("variant_abbr", True)),
                min_chars=max(2, min(12, int(cfg.get("variant_min_chars", 3) or 3))),
                fuzzy=bool(cfg.get("variant_fuzzy", False)),
            )
        except Exception:
            return []

    def handle_text(self, group_id: str, user_id: str, text: str, username: str = "",
                    extra_keywords: list[str] | None = None, *, force: bool = False, origin: str = "",
                    meta: dict | None = None) -> dict:
        cfg = self.store.all_group_settings(group_id)
        if not force and not bool(cfg.get("audit_enabled", False)):
            self._log_msg("DEBUG", "audit disabled; skip", group_id, op="skip", result="skipped")
            return {"result": "skipped", "reason": "audit_disabled"}
        wl = [str(x).strip() for x in (cfg.get("whitelist") or []) if str(x).strip()]
        if wl and (str(user_id) in wl or any(w in str(text) for w in wl)):
            self._log_msg("INFO", "whitelist matched; skip moderation", group_id, op="whitelist", result="normal")
            return {"result": "normal", "source": "whitelist", "matched": [], "reason": "whitelist", "cache_hit": False}
        keywords = _keywords(cfg.get("keywords", []))
        for kw in extra_keywords or []:
            if str(kw).strip() and str(kw) not in keywords:
                keywords.append(str(kw))
        try:
            patterns = self._regex_patterns(group_id, cfg)
        except Exception:
            patterns = []
        res = self.engine.evaluate(
            group_id, text, keywords, patterns=patterns,
            enable_keyword=bool(cfg.get("enable_keyword", True)),
            enable_model=bool(cfg.get("enable_model", False)),
            rules_version=str(cfg.get("rules_version", "")),
        )
        # Keyword-dimension enhancement: variant detection runs only when literal
        # keyword layer missed and the group opted in.
        if (res.get("result") == "normal" and bool(cfg.get("enable_keyword", True))
                and bool(cfg.get("variant_enabled", False)) and keywords):
            try:
                vhits = self._variant_hits(text, keywords, cfg)
            except Exception:
                vhits = []
            if vhits:
                methods = [str(h.get("method") or "") for h in vhits if h.get("method")]
                res = {**res, "result": "violation", "source": "keyword_variant",
                       "matched": ["变体:" + m for m in methods],
                       "reason": "疑似变体命中（" + "、".join(methods) + "）",
                       "cache_hit": False, "severity": "low",
                       "category_code": "", "category_public": "关键词变体疑似",
                       "category_label": "关键词变体疑似", "severity_label": "轻微（疑似变体）",
                       "confidence": 0.6}
        if _should_record(cfg, str(res.get("result", ""))):
            meta_d = meta or {}
            vid = self.store.record_verdict(
                group_id, res["result"], user_id=user_id,
                source=(f"{origin}:{res.get('source', '')}" if origin else res.get("source", "")),
                matched=res.get("matched"), text_hash=res.get("normalized_hash", ""),
                reason=res.get("reason", ""),
                action=(("dry_run" if cfg.get("dry_run", True) else "pending") if res["result"] == "violation" else "none"),
                content_text=text, dry_run=(1 if (res["result"] == "violation" and cfg.get("dry_run", True)) else 0),
                msg_id=str(meta_d.get("msg_id") or ""), reporter=str(meta_d.get("reporter") or ""),
                target_name=str(meta_d.get("target_name") or username or ""),
                severity=str(res.get("severity") or meta_d.get("severity") or ""),
                category_code=str(res.get("category_code") or ""),
                category_public=str(res.get("category_public") or ""),
                confidence=float(res.get("confidence") or 0),
                cached_tokens=int(res.get("cached_tokens") or 0),
                cache_hit=(1 if res.get("cache_hit") else 0),
            )
            res["verdict_id"] = vid
        return res

    async def handle_text_async(self, group_id: str, user_id: str, text: str, username: str = "",
                                extra_keywords: list[str] | None = None, *, force: bool = False, origin: str = "",
                                meta: dict | None = None, use_cache: bool = True) -> dict:
        """Async version: keyword/cache first, optional AstrBot model call if needs_model."""
        res = self.handle_text(group_id, user_id, text, username, extra_keywords, force=force, origin=origin, meta=meta)
        if res.get("result") != "needs_model" or self.model_caller is None:
            return res
        cfg = self.store.all_group_settings(group_id)
        try:
            try:
                out = await self.model_caller(group_id, text, cfg, res, use_cache=use_cache)
            except TypeError:
                out = await self.model_caller(group_id, text, cfg, res)
            if not isinstance(out, dict) or out.get("result") not in ("normal", "violation"):
                raise ValueError("invalid model result")
            res = {**res, "result": out["result"], "source": "model", "matched": [],
                   "reason": str(out.get("reason") or "")[:300],
                   "cache_hit": bool(out.get("cache_hit") or out.get("model_cache_hit"))}
            for _k in ("category_code", "category_label", "category_desc", "category_public",
                       "severity", "severity_label", "confidence",
                       "prompt_tokens", "completion_tokens", "total_tokens", "cached_tokens"):
                if _k in out:
                    res[_k] = out[_k]
        except Exception as exc:
            res = {**res, "result": "needs_model", "reason": f"model_failed:{type(exc).__name__}"}
        if _should_record(cfg, str(res.get("result", ""))):
            meta_d = meta or {}
            vid = self.store.record_verdict(
                group_id, res["result"], user_id=user_id,
                source=(f"{origin}:{res.get('source', 'model')}" if origin else res.get("source", "model")),
                matched=res.get("matched"), text_hash=res.get("normalized_hash", ""),
                reason=res.get("reason", ""),
                action=(("dry_run" if cfg.get("dry_run", True) else "pending") if res["result"] == "violation" else "none"),
                content_text=text, prompt_tokens=int(res.get("prompt_tokens") or 0),
                completion_tokens=int(res.get("completion_tokens") or 0),
                total_tokens=int(res.get("total_tokens") or 0),
                dry_run=(1 if (res["result"] == "violation" and cfg.get("dry_run", True)) else 0),
                msg_id=str(meta_d.get("msg_id") or ""), reporter=str(meta_d.get("reporter") or ""),
                target_name=str(meta_d.get("target_name") or username or ""),
                severity=str(res.get("severity") or meta_d.get("severity") or ""),
                category_code=str(res.get("category_code") or ""),
                category_public=str(res.get("category_public") or ""),
                confidence=float(res.get("confidence") or 0),
                cached_tokens=int(res.get("cached_tokens") or 0),
            )
            res["verdict_id"] = vid
        return res
