"""审核执行与变体累积（原 main 服务方法，机械搬迁）。"""

from __future__ import annotations

import time

from ...kernel.timefmt import fmt_duration

try:
    from .... import moderation
except ImportError:  # 测试环境
    import moderation  # type: ignore
try:
    from ....qq_api import QQApi
except ImportError:
    from qq_api import QQApi  # type: ignore


async def _mod_execute(host, event, group, rep, verdict, settings):
        """按判定结果执行动作。返回执行摘要（含话术所需字段）。"""
        # 归因不可靠时一律只判定、不处罚：
        # - unattributed：引用超出缓存窗口，拿不到发送者
        # - match_ambiguous：有多条同文候选，选中哪条都可能是错的（禁错人的代价远大于漏判）
        forced_only = bool(rep.get("unattributed") or rep.get("match_ambiguous"))
        out = {
            "violation": bool(verdict.get("violation")),
            "basis": verdict.get("basis"),
            "category": verdict.get("category") or "other",
            "severity": str(verdict.get("severity") or ""),
            "confidence": verdict.get("confidence", 0),
            "reason": verdict.get("reason") or "",
            "rule_name": "",
            "seconds": 0,
            "duration": "",
            "executed": False,
            "skipped_reason": "",
            "recall_note": "",
            "dry_run": bool(settings.get("dry_run", True)) or forced_only,
            "unattributed": bool(rep.get("unattributed")),
            "ambiguous": bool(rep.get("match_ambiguous")),
            "cached": bool(verdict.get("from_cache")),
        }
        if not out["violation"]:
            return out
        plan = host._mod_plan(group, verdict, rep, settings=settings)
        out.update({
            "action": plan["action"],
            "rule_name": plan["rule_name"],
            "rule_id": plan["rule_id"],
            "match_by": plan["match_by"],
            "source": plan["source"],
            "severity": plan["severity"] or out["severity"],
            "seconds": plan["seconds"] if plan["action"] == "mute" else 0,
            "duration": plan["duration"] if plan["action"] == "mute" else "",
            "prior_offenses": plan["prior_offenses"],
            "escalation": plan["escalation"],
            "escalation_capped": bool(plan["escalation_capped"]),
            "policy_trace": plan.get("trace") or {},
        })
        kind = plan["action"]
        if kind == "none":
            out["skipped_reason"] = plan.get("reason") or "未触发处罚"
            host.logger.debug(
                f"{host._ctx(event.get_platform_id(), group)}[审核] 未处罚：{out['skipped_reason']}"
            )
            return out

        target = str(rep.get("sender") or "")
        if not target:
            out["skipped_reason"] = "无法确定被举报消息的发送者（消息过久未在缓存中）"
            return out
        # 豁免：管理员 / 白名单成员
        wl = [str(x) for x in (settings.get("whitelist") or [])]
        if (target in wl or str(rep.get("member_role") or "").lower() in ("owner", "admin")
                or host._is_qq_admin_openid(group, target)):
            out["skipped_reason"] = "该成员在豁免名单中"
            return out
        host.logger.info(
            f"{host._ctx(event.get_platform_id(), group, target)}[审核] 决策 action={kind} "
            f"时长={out.get('duration') or '-'} 前科={plan.get('prior_offenses')} "
            f"倍率×{plan.get('escalation')} 来源={plan.get('source')} 规则={plan.get('rule_name') or '-'}"
        )

        if out["dry_run"]:
            out["skipped_reason"] = "试运行模式，未实际执行"
            return out

        # 待办不需要任何 API 客户端，但如果计划要求「先撤回」，这里顺手把内容撤下来
        if kind == "todo":
            if plan.get("recall"):
                out["recall_note"] = await host._mod_try_recall(event, group, rep, settings)
            out["pending_review"] = True
            out["executed"] = False
            out["skipped_reason"] = out.get("skipped_reason") or "转人工复核"
            host.logger.info(f"{host._ctx(event.get_platform_id(), group, str(rep.get('sender') or ''))}[审核] 转人工待办：{out['skipped_reason']}")
            return out

        # 1) 撤回：警告与禁言都可能用到；失败不影响后续动作。
        # 官方限制：非管理员只能撤自己的消息（40062003）；超过 2 分钟不可撤回（40064004）。
        if kind in ("mute", "warn") and (kind == "mute" or plan.get("recall")):
            out["recall_note"] = await host._mod_try_recall(event, group, rep, settings)

        if kind == "warn":
            # 警告靠消息通道，不需要 API 客户端；发完即收口
            out["executed"] = True
            await host._send_mod_warning(event, group, rep, out, plan)
            host.logger.info(
                f"{host._ctx(event.get_platform_id(), group, target)}[审核] 已警告 severity={out.get('severity')} conf={out.get('confidence')}"
            )
            return out

        api = host._api_for_group_or_default(group, fallback_pid=event.get_platform_id())
        if api is None:
            out["skipped_reason"] = "无可用 API 客户端"
            return out

        # 2) 禁言
        expire_ts = time.time() + int(out["seconds"])
        try:
            ok, err = await host._run_action(
                api.set_mute(group, target, mute_expire_at=QQApi.format_rfc3339(expire_ts), op="add")
            )
            if not ok:
                out["executed"] = False
                out["skipped_reason"] = err
                return out
        except Exception as e:
            host.logger.error(f"{host._ctx(event.get_platform_id(), group, target)}[审核] 禁言失败: {e}")
            out["skipped_reason"] = f"禁言失败：{e}"
            return out
        out["executed"] = True
        try:
            host._add_mute_record(
                group_openid=group,
                platform_id=event.get_platform_id(),
                member_openid=target,
                username=str(rep.get("sender_name") or ""),
                reason=f"举报审核：{out['reason']}"[:120],
                seconds=int(out["seconds"]),
                expire_ts=expire_ts,
                operator=event.get_sender_id(),
                operator_name=f"举报人:{event.get_sender_name() or ''}",
            )
        except Exception as e:
            host.logger.debug(f"{host._ctx(event.get_platform_id(), group, target)}[审核] 写入禁言历史失败: {e}")
        return out
