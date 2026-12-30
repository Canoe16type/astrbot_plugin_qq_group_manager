"""Smart tiered penalty planner (pure logic, ported from 1.20).

Principles:
- With smart_penalty OFF: use the group's fixed moderation_action + mute_minutes.
- With smart_penalty ON: the model only decides nature (severity/category/confidence);
  code decides the action and duration from severity + prior offenses + thresholds.
"""
from __future__ import annotations

SEVERITY_SECONDS = {"low": 600, "medium": 3600, "high": 86400}
TIER_ORDER = ["low", "medium", "high"]


def _normalize_severity(value: str) -> str:
    s = str(value or "").strip().lower()
    return s if s in SEVERITY_SECONDS else "medium"


def severity_seconds(severity: str) -> int:
    return int(SEVERITY_SECONDS.get(_normalize_severity(severity), 3600))


def plan_penalty(cfg: dict, res: dict, prior_offenses: int, gs: dict, default_seconds: int = 600) -> dict:
    cfg = cfg or {}; gs = gs or {}; res = res or {}
    try:
        priors = max(0, int(prior_offenses or 0))
    except Exception:
        priors = 0
    ev_sev = _normalize_severity(res.get("severity") or "")
    if not res.get("severity") and res.get("source") in {"keyword", "vision"}:
        ev_sev = "medium"
    configured_action = str(cfg.get("moderation_action") or "notice")
    if cfg.get("mute_minutes") is not None:
        configured_seconds = max(60, int(cfg.get("mute_minutes") or 10) * 60)
    else:
        configured_seconds = max(60, int(default_seconds or 600))
    smart = bool(gs.get("smart_penalty", False))
    plan = {
        "action": configured_action, "smart": smart,
        "recall": configured_action in {"recall", "recall_mute"},
        "mute": configured_action in {"mute", "recall_mute"},
        "warn": configured_action in {"notice", "recall_mute"},
        "todo": False,
        "seconds": configured_seconds if configured_action in {"mute", "recall_mute"} else 0,
        "minutes": (configured_seconds // 60) if configured_action in {"mute", "recall_mute"} else 0,
        "severity_original": ev_sev, "severity_effective": ev_sev,
        "prior_offenses": priors, "escalation": 1.0,
        "confidence": float(res.get("confidence") or 0),
        "reason": "智能分级未开启，使用群固定动作与时长",
    }
    if not smart:
        return plan

    # Deterministic layers (keyword/vision hits) count as high confidence.
    conf = float(res.get("confidence") or 0)
    matched = res.get("matched") or []
    src = str(res.get("source") or "")
    if conf <= 0 and (matched or "keyword" in src or src == "vision"):
        conf = 1.0
    plan["confidence"] = conf
    try:
        thr = float(gs.get("confidence_threshold") or 0.75)
        warn_thr = float(gs.get("warn_confidence_threshold") or 0.6)
    except Exception:
        thr, warn_thr = 0.75, 0.6
    thr = max(0.0, min(1.0, thr)); warn_thr = max(0.0, min(thr, warn_thr))

    if conf < thr:
        if ev_sev == "high":
            plan.update(action="todo", todo=True, recall=True, mute=False, warn=False, seconds=0, minutes=0,
                        severity_effective="high",
                        reason=f"高危但置信度 {conf:.2f} < {thr:.2f}，已撤回并转人工复核")
            return plan
        if conf >= warn_thr:
            recall = ev_sev != "low"
            plan.update(action=("recall_warn" if recall else "notice"), recall=recall, mute=False, warn=True,
                        seconds=0, minutes=0,
                        reason=f"置信度 {conf:.2f} 低于阈值 {thr:.2f}，仅警告不处罚")
            return plan
        plan.update(action="none", recall=False, mute=False, warn=False, seconds=0, minutes=0,
                    reason=f"置信度 {conf:.2f} < {warn_thr:.2f}，置信度过低不处罚")
        return plan

    # Prior-offense tier bump: every bump_at priors raises tier by one, max 2 tiers.
    bump_at = int(gs.get("smart_tier_bump_at") if gs.get("smart_tier_bump_at") is not None else 2)
    force_at = int(gs.get("smart_force_mute_priors") or 0)
    # bump_at = 0 表示关闭“前科升档”（原写法 max(1,0) 会把 0 变成每 1 次就升档，语义相反）
    steps = min(len(TIER_ORDER) - 1, priors // bump_at) if (priors > 0 and bump_at > 0) else 0
    orig_idx = TIER_ORDER.index(ev_sev)
    eff_idx = min(orig_idx + steps, len(TIER_ORDER) - 1)
    actual_steps = eff_idx - orig_idx
    eff_sev = TIER_ORDER[eff_idx]
    force_hit = force_at > 0 and priors >= force_at
    if force_hit:
        eff_sev = "high"
    plan["severity_effective"] = eff_sev

    if eff_sev == "high":
        base_sec = SEVERITY_SECONDS["high"] if force_hit else severity_seconds(ev_sev)
        try:
            max_secs = max(60, int(gs.get("max_mute_seconds") or 604800))
            max_mult = max(1.0, min(float(gs.get("smart_max_multiplier") or 3.0), 10.0))
        except Exception:
            max_secs, max_mult = 604800, 3.0
        mult = min(1.0 + priors * 0.5, max_mult) if priors > 0 else 1.0
        seconds = int(round(base_sec * mult))
        seconds = max(60, min(seconds, max_secs))
        minutes = max(1, int(round(seconds / 60)))
        reasons = [f"性质={ev_sev}"]
        if force_hit:
            reasons.append(f"前科{priors}次达到强制禁言阈值{force_at}")
        elif actual_steps > 0:
            reasons.append(f"前科{priors}次升档{orig_idx}→{eff_idx}")
        if mult > 1.0:
            reasons.append(f"时长倍率×{mult:.2f}")
        plan.update(action="mute", recall=False, mute=True, warn=False, seconds=seconds, minutes=minutes,
                    escalation=round(mult, 2), reason="；".join(reasons))
        return plan
    if eff_sev == "medium":
        plan.update(action="recall_warn", recall=True, mute=False, warn=True, seconds=0, minutes=0,
                    reason=f"性质={ev_sev}" + (f"，前科{priors}次升档为中度" if actual_steps > 0 else "") + "，撤回并警告")
        return plan
    plan.update(action="notice", recall=False, mute=False, warn=True, seconds=0, minutes=0,
                reason=f"性质={ev_sev}，仅警告")
    return plan
