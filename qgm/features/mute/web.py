"""禁言/撤回历史 Web API。"""

from __future__ import annotations

from astrbot.api.web import json_response, request

from ...kernel.timefmt import fmt_ts
try:
    from ....qq_api import QQApiError
except ImportError:
    from qq_api import QQApiError  # type: ignore


async def web_mutes(host):
        """GET /mutes?group_openid=xxx 当前禁言状态（实时查 QQ）。

        不传 group_openid（或传 all）＝把每个已知群都查一遍并带群名汇总；传具体群
        就只看那个群。多群 / 多机器人时前端靠 group_display / bot 字段区分。
        """
        sel, err = host._pick_groups(request.query.get("group_openid", type=str) or "")
        if err:
            return json_response(err)
        members: list[dict] = []
        errors: list[dict] = []
        group_rules: list[dict] = []
        for e in sel:
            g, pid = e["group_openid"], e["platform_id"]
            label = e.get("display") or g[:12]
            try:
                data = await host._get_api(pid).get_mute_state(g)
            except QQApiError as ex:
                errors.append({"group_openid": g, "group_display": label, "error": str(ex)})
                continue
            rule = data.get("global_rule") or {}
            summary = host._mute_rule_summary(rule)
            if summary["mode"] not in ("", "none"):
                group_rules.append({"group_openid": g, "group_display": label, **summary})
            for m in data.get("members") or []:
                row = dict(m)
                row["group_openid"] = g
                row["group_display"] = label
                row["bot"] = e.get("bot") or ""
                members.append(row)
        single = len(sel) == 1
        return json_response({
            "scope": "group" if single else "all",
            "group_openid": sel[0]["group_openid"] if single else "",
            "platform_id": sel[0]["platform_id"] if single else "",
            "group_display": (sel[0].get("display") or "") if single else "",
            "global_rule": group_rules[0] if (single and group_rules) else None,
            "groups": host._group_entries(),
            "selected": [e["group_openid"] for e in sel],
            "members": members,
            "group_rules": group_rules,
            "errors": errors,
        })
