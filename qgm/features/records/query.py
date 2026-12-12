"""统一记录查询层。

只读现有四类存储，不迁移、不改变写入格式。
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

from ..kick import record as kick_record


KINDS = ("verdict", "mute", "recall", "kick")
PREFIX = {"verdict": "V", "mute": "M", "recall": "R", "kick": "K"}


@dataclass(frozen=True)
class RecordRow:
    kind: str
    id: int
    display_id: str
    group: str
    ts: float
    target_ids: tuple[str, ...] = ()
    target_name: str = ""
    actor_id: str = ""
    actor_name: str = ""
    action: str = ""
    result: str = ""
    ok: Optional[bool] = None
    reason: str = ""
    detail: dict = field(default_factory=dict)
    legacy: bool = False

    @property
    def target_id(self) -> str:
        return self.target_ids[0] if self.target_ids else ""

    def to_dict(self) -> dict:
        return {
            "kind": self.kind, "id": self.id, "display_id": self.display_id,
            "group": self.group, "ts": self.ts, "target_ids": list(self.target_ids),
            "target_name": self.target_name, "actor_id": self.actor_id,
            "actor_name": self.actor_name, "action": self.action,
            "result": self.result, "ok": self.ok, "reason": self.reason,
            "detail": dict(self.detail), "legacy": self.legacy,
        }


def _int(v: Any, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _float(v: Any, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _verdict_row(rec: dict) -> RecordRow:
    target = str(rec.get("target") or "")
    executed = bool(rec.get("executed"))
    dry = bool(rec.get("dry_run"))
    if dry:
        result = "试运行"
    elif executed:
        result = "已执行"
    elif rec.get("pending_review"):
        result = "待人工"
    else:
        result = "未执行"
    return RecordRow(
        kind="verdict", id=_int(rec.get("id")), display_id="",
        group=str(rec.get("group") or ""), ts=_float(rec.get("created_at")),
        target_ids=(target,) if target else (), target_name=str(rec.get("target_name") or ""),
        actor_id=str(rec.get("operator") or ""), actor_name=str(rec.get("operator_name") or "自动审核"),
        action=str(rec.get("action") or "none"), result=result, ok=executed,
        reason=str(rec.get("reason") or ""),
        detail={
            "category": rec.get("category") or "",
            "category_public": rec.get("category_public") or "",
            "severity_label": rec.get("severity_label") or "",
            "rule_name": rec.get("rule_name") or "",
            "ban_seconds": _int(rec.get("ban_seconds")),
            "pending_review": bool(rec.get("pending_review")),
            "dry_run": dry,
            "match_by": rec.get("match_by") or "",
            "model": rec.get("model") or "",
            "usage": rec.get("usage") or {},
            "appeal_status": rec.get("appeal_status") or "",
            "appeal_result": rec.get("appeal_result") or "",
            "latency_ms": rec.get("latency_ms") or 0,
            "violation": bool(rec.get("violation")),
            "variant": rec.get("variant") or {},
            "variant_note": rec.get("variant_note") or "",
            "variant_recalled": bool(rec.get("variant_recalled")),
        },
        legacy=not bool(target),
    )


def _mute_row(rec: dict) -> RecordRow:
    target = str(rec.get("member_openid") or "")
    status = str(rec.get("status") or "active")
    result = {"active": "禁言中", "unmuted": "已解禁", "expired": "已到期"}.get(status, status)
    return RecordRow(
        kind="mute", id=_int(rec.get("id")), display_id="",
        group=str(rec.get("group_openid") or ""), ts=_float(rec.get("mute_at")),
        target_ids=(target,) if target else (), target_name=str(rec.get("username") or ""),
        actor_id=str(rec.get("operator") or ""), actor_name=str(rec.get("operator_name") or ""),
        action="mute", result=result, ok=True, reason=str(rec.get("reason") or ""),
        detail={
            "seconds": _int(rec.get("seconds")),
            "duration_text": rec.get("duration_text") or "",
            "status": status,
            "source": rec.get("source") or "",
            "expire_at": _float(rec.get("expire_at")),
        },
        legacy=not bool(target),
    )


def _recall_row(rec: dict) -> RecordRow:
    target = str(rec.get("target_openid") or "")
    return RecordRow(
        kind="recall", id=_int(rec.get("id")), display_id="",
        group=str(rec.get("group_openid") or ""), ts=_float(rec.get("recalled_at")),
        target_ids=(target,) if target else (), target_name=str(rec.get("target_name") or ""),
        actor_id=str(rec.get("operator") or ""), actor_name=str(rec.get("operator_name") or ""),
        action="recall", result="已撤回", ok=True, reason="",
        detail={
            "source": rec.get("source") or "",
            "message_id": rec.get("message_id") or "",
            "event_id": rec.get("event_id") or "",
        },
        legacy=not bool(target),
    )


def _kick_row(rec: dict) -> RecordRow:
    targets = rec.get("targets") if isinstance(rec.get("targets"), list) else []
    ids = tuple(str(t.get("openid") or "") for t in targets if isinstance(t, dict) and t.get("openid"))
    names = "、".join(str(t.get("name") or "") for t in targets if isinstance(t, dict) and t.get("name"))
    ok = bool(rec.get("ok"))
    return RecordRow(
        kind="kick", id=_int(rec.get("id")), display_id="",
        group=str(rec.get("group") or ""), ts=_float(rec.get("ts")),
        target_ids=ids, target_name=names,
        actor_id=str(rec.get("operator") or ""), actor_name=str(rec.get("operator_name") or ""),
        action="kick", result="已踢出" if ok else "失败", ok=ok,
        reason=str(rec.get("reason") or ""),
        detail={
            "error_code": rec.get("err_code") or "",
            "error_msg": rec.get("err_msg") or "",
            "count": len(ids),
        },
        legacy=not bool(ids),
    )


def _with_display(row: RecordRow) -> RecordRow:
    return RecordRow(**{**row.__dict__, "display_id": f"{PREFIX[row.kind]}{row.id}"})


def _mtime(path) -> tuple[int, int]:
    try:
        st = os.stat(path)
        return int(st.st_mtime_ns), int(st.st_size)
    except OSError:
        return 0, 0


def _signature(host, group: str) -> tuple:
    """记录源变化签名：内存历史长度 + 文件 mtime/size。"""
    def _hist(lst):
        return tuple((r.get("id"), r.get("status"), r.get("mute_at"), r.get("seconds")) for r in (lst or []))
    if group:
        mute = _hist(host._mute_history.get(group))
        recall = _hist(host._recall_history.get(group))
    else:
        mute = tuple(_hist(v) for v in host._mute_history.values())
        recall = tuple(_hist(v) for v in host._recall_history.values())
    try:
        kick = _mtime(kick_record._path(host))
    except Exception:
        kick = (0, 0)
    try:
        verdict = _mtime(host.mod._verdict_log)
    except Exception:
        verdict = (0, 0)
    return mute, recall, verdict, kick


def _build_rows(host, group: str):
    rows = []
    for rec in host.mod.list_verdicts(group=group, limit=1_000_000):
        rows.append(_with_display(_verdict_row(rec)))
    for rec in (host._mute_history.get(group) or []) if group else [
        r for lst in host._mute_history.values() for r in lst
    ]:
        rows.append(_with_display(_mute_row(rec)))
    for rec in (host._recall_history.get(group) or []) if group else [
        r for lst in host._recall_history.values() for r in lst
    ]:
        rows.append(_with_display(_recall_row(rec)))
    for rec in kick_record.iter_rows(host, group=group):
        rows.append(_with_display(_kick_row(rec)))

    # AI 一次处罚会同时写 verdict + mute/recall 历史；同群同对象 15s 内视为同一处罚。
    def bucket(ts: float) -> int:
        return int(ts // 15)

    verdict_index = {}
    for v in rows:
        if v.kind == "verdict" and v.target_id:
            verdict_index.setdefault((v.group, v.target_id, bucket(v.ts)), []).append(v)

    for r in rows:
        if r.kind not in ("mute", "recall"):
            continue
        if not r.target_id:
            yield r
            continue
        source = str(r.detail.get("source") or "").lower()
        if "manual" in source or "human" in source:
            yield r
            continue
        candidates = []
        b = bucket(r.ts)
        for k in (b - 1, b, b + 1):
            candidates.extend(verdict_index.get((r.group, r.target_id, k), ()))
        related = min(candidates, key=lambda v: abs(v.ts - r.ts), default=None)
        if related is not None and abs(related.ts - r.ts) > 15:
            related = None
        if related is not None:
            actions = related.detail.setdefault("related_actions", [])
            if r.action not in actions:
                actions.append(r.action)
            continue
        yield r
    for r in rows:
        if r.kind not in ("mute", "recall"):
            yield r


def _cached(host, group: str):
    key = str(group or "")
    sig = _signature(host, group)
    cache = getattr(host, "_records_cache", None)
    if isinstance(cache, dict):
        hit = cache.get((key, sig))
        if hit:
            return hit
    rows = list(_build_rows(host, group))
    index = {r.display_id: r for r in rows}
    value = (rows, index)
    if not isinstance(cache, dict):
        cache = {}
    cache.clear()  # 只保留当前签名，避免按筛选累积
    cache[(key, sig)] = value
    host._records_cache = cache
    return value


def invalidate(host) -> None:
    try:
        host._records_cache = {}
    except Exception:
        # noqa: BLE001  # silent-cleanup —— 缓存失效失败不影响主查询
        pass


def iter_rows(host, group: str = "") -> Iterable[RecordRow]:
    """按群遍历全部记录（跨类型），不排序；命中缓存。"""
    yield from _cached(host, group)[0]


def _filtered(host, group: str = "", kinds: Optional[Iterable[str]] = None,
              target_id: str = "", target_text: str = "", since: float = 0.0) -> list[RecordRow]:
    want = {str(k) for k in kinds} if kinds else set(KINDS)
    want &= set(KINDS)
    q = str(target_text or "").strip().lower()
    out = []
    for row in _cached(host, group)[0]:
        if row.kind not in want:
            continue
        if target_id and target_id not in row.target_ids:
            continue
        if q:
            names = str(row.target_name or "").lower()
            if q not in names and not any(str(t).lower().endswith(q) for t in row.target_ids):
                continue
        if since and row.ts < since:
            continue
        out.append(row)
    out.sort(key=lambda r: (r.ts, r.id), reverse=True)
    return out


def query(host, group: str = "", kinds: Optional[Iterable[str]] = None,
          target_id: str = "", target_text: str = "", since: float = 0.0,
          limit: int = 50) -> list[RecordRow]:
    """统一查询，按时间倒序；命令侧最多 50 条。"""
    return _filtered(host, group, kinds, target_id, target_text, since)[: max(1, min(50, int(limit or 50)))]


def query_page(host, group: str = "", kinds: Optional[Iterable[str]] = None,
               target_id: str = "", target_text: str = "", since: float = 0.0,
               page: int = 1, per_page: int = 20):
    """分页查询，返回 (当前页记录, 总数)。"""
    rows = _filtered(host, group, kinds, target_id, target_text, since)
    total = len(rows)
    per_page = max(1, min(50, int(per_page or 20)))
    page = max(1, int(page or 1))
    start = (page - 1) * per_page
    return rows[start:start + per_page], total


def record_summary(host, group: str = "", target_text: str = "", since: float = 0.0) -> dict:
    """一次扫描同时得到类型计数与今日/累计模型用量。"""
    rows = _filtered(host, group, None, "", target_text, 0)
    counts = {k: 0 for k in KINDS}
    counts["total"] = 0
    day = day_start()
    today_counts = {k: 0 for k in KINDS}
    today_counts["total"] = 0
    totals = {"calls": 0, "input": 0, "cached": 0, "output": 0, "latency": 0}
    todays = {"calls": 0, "input": 0, "cached": 0, "output": 0, "latency": 0}
    for row in rows:
        counts[row.kind] = counts.get(row.kind, 0) + 1
        counts["total"] += 1
        if row.ts >= day:
            today_counts[row.kind] = today_counts.get(row.kind, 0) + 1
            today_counts["total"] += 1
        if row.kind != "verdict":
            continue
        usage = (row.detail or {}).get("usage") or {}
        if not usage:
            continue
        for bucket in (totals, todays if row.ts >= day else None):
            if bucket is None:
                continue
            bucket["calls"] += 1
            bucket["input"] += int(usage.get("input") or 0)
            bucket["cached"] += int(usage.get("cached") or 0)
            bucket["output"] += int(usage.get("output") or 0)
            bucket["latency"] += int((row.detail or {}).get("latency_ms") or 0)
    def usage_obj(b):
        prompt = b["input"] + b["cached"]
        return {
            "judged": 0, "confirmed": 0, "executed": 0, "actions": {},
            "calls": b["calls"], "input": b["input"], "cached": b["cached"],
            "output": b["output"], "total": prompt + b["output"],
            "cache_rate": round(b["cached"] / prompt, 3) if prompt else 0.0,
            "avg_latency_ms": round(b["latency"] / b["calls"]) if b["calls"] else 0,
        }
    return {
        "counts": counts,
        "today_counts": today_counts,
        "model_usage": {"today": usage_obj(todays), "total": usage_obj(totals)},
    }


def kind_counts(host, group: str = "", target_text: str = "", since: float = 0.0) -> dict:
    """当前筛选下各类型记录数量。"""
    rows = _filtered(host, group, None, "", target_text, since)
    counts = {k: 0 for k in KINDS}
    for row in rows:
        counts[row.kind] = counts.get(row.kind, 0) + 1
    counts["total"] = len(rows)
    return counts


def day_start(ts: float | None = None) -> float:
    now = time.localtime(ts if ts is not None else time.time())
    return time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 0, 0, 0, 0, 0, -1))


def verdict_stats(host, group: str = "", since: float = 0.0) -> dict:
    """当前群指定时间后的判定/违规/处罚与 usage 汇总。"""
    rows = _filtered(host, group, ["verdict"], "", "", since)
    judged = len(rows)
    confirmed = sum(1 for r in rows if (r.detail or {}).get("violation"))
    executed = sum(1 for r in rows if r.result == "已执行")
    actions = {}
    for r in rows:
        key = str(r.action or "none")
        actions[key] = actions.get(key, 0) + 1
    calls = input_tokens = cached_tokens = output_tokens = latency = 0
    for r in rows:
        usage = (r.detail or {}).get("usage") or {}
        if not usage:
            continue
        calls += 1
        input_tokens += int(usage.get("input") or 0)
        cached_tokens += int(usage.get("cached") or 0)
        output_tokens += int(usage.get("output") or 0)
        latency += int((r.detail or {}).get("latency_ms") or 0)
    prompt = input_tokens + cached_tokens
    return {
        "judged": judged, "confirmed": confirmed, "executed": executed,
        "actions": actions, "calls": calls,
        "input": input_tokens, "cached": cached_tokens,
        "output": output_tokens, "total": prompt + output_tokens,
        "cache_rate": round(cached_tokens / prompt, 3) if prompt else 0.0,
        "avg_latency_ms": round(latency / calls) if calls else 0,
    }


def verdict_day_stats(host, group: str = "") -> dict:
    return verdict_stats(host, group, day_start())


def usage_summary(host, group: str = "", kinds: Optional[Iterable[str]] = None,
                  target_text: str = "", since: float = 0.0) -> dict:
    """当前筛选下模型调用用量（只统计有 usage 的判定记录）。"""
    rows = _filtered(host, group, kinds or ["verdict"], "", target_text, since)
    calls = input_tokens = cached_tokens = output_tokens = latency = 0
    for row in rows:
        usage = (row.detail or {}).get("usage") or {}
        if not usage:
            continue
        calls += 1
        input_tokens += int(usage.get("input") or 0)
        cached_tokens += int(usage.get("cached") or 0)
        output_tokens += int(usage.get("output") or 0)
        latency += int((row.detail or {}).get("latency_ms") or 0)
    prompt = input_tokens + cached_tokens
    return {
        "calls": calls,
        "input": input_tokens,
        "cached": cached_tokens,
        "output": output_tokens,
        "total": prompt + output_tokens,
        "cache_rate": round(cached_tokens / prompt, 3) if prompt else 0.0,
        "avg_latency_ms": round(latency / calls) if calls else 0,
    }


def get(host, display_id: str, group: str = "") -> Optional[RecordRow]:
    """按 V12/M3/R4/K5 取单条；找不到返回 None。"""
    text = str(display_id or "").strip().upper().lstrip("#")
    if len(text) < 2 or text[0] not in "VMRK":
        return None
    try:
        want_id = int(text[1:])
    except ValueError:
        return None
    row = _cached(host, group)[1].get(text)
    if row is not None and row.id == want_id:
        return row
    return None
