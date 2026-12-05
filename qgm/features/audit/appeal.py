"""处罚申诉：按钮回调 → 同一审核链路复核 → 误判撤销。"""

from __future__ import annotations

import json
import time
from pathlib import Path

from ...integrations import button_kit


def _path(host) -> Path:
    return Path(host._plugin_data_dir()) / "appeals.json"


def _load(host) -> dict:
    try:
        return json.loads(_path(host).read_text(encoding="utf-8"))
    except Exception:
        return {"items": []}


def _save(host, data: dict) -> None:
    p = _path(host)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


async def send_button(host, rec: dict, event=None) -> None:
    """用处罚消息的被动回复附带申诉按钮；没有 msg_id 就不发。"""
    action = str(rec.get("action") or "")
    if action not in ("mute", "recall") or not rec.get("target"):
        return
    btn = button_kit.make_button(
        "qgm-appeal", "申请复核", f"qgm:appeal:{rec.get('id')}",
        permission="everyone", unsupport_tips="QQ 版本不支持按钮",
    )
    kb = button_kit.make_keyboard([[btn]])
    try:
        msg_id = str(getattr(getattr(event, "message_obj", None), "message_id", "") or "") if event is not None else ""
        if not msg_id:
            return
        pid = ""
        try:
            pid = str(event.get_platform_id() or "") if event is not None else ""
        except Exception:
            pid = ""
        api = host._api_for_group_or_default(str(rec.get("group") or ""), pid)
        if api is None:
            return
        await api.send_group_message(
            str(rec.get("group") or ""),
            "如认为本次处罚有误，可点击「申请复核」；仅本人可提交，复核使用同一审核标准。",
            msg_id=msg_id, keyboard=kb,
        )
    except Exception:  # noqa: silent-cleanup（被动按钮失败不影响处罚）
        pass


async def handle_button(host, event, vid: int) -> bool:
    group = str(event.get_group_id() or "")
    sender = str(event.get_sender_id() or "")
    rec = host.mod.get_verdict(vid)
    if not rec or str(rec.get("group") or "") != group:
        await host._reply_button_result(event, group, event.get_platform_id(), "记录不存在或不属于本群。")
        return True
    if str(rec.get("target") or "") != sender:
        await host._reply_button_result(event, group, event.get_platform_id(), "只能由被处罚本人申请复核。")
        return True
    if rec.get("revoked"):
        await host._reply_button_result(event, group, event.get_platform_id(), "该处罚已撤销。")
        return True
    if str(rec.get("action") or "") not in ("mute", "recall"):
        await host._reply_button_result(event, group, event.get_platform_id(), "该记录不支持复核。")
        return True

    data = _load(host)
    items = data.setdefault("items", [])
    if any(str(x.get("verdict_id")) == str(vid) and x.get("status") == "pending" for x in items):
        await host._reply_button_result(event, group, event.get_platform_id(), "复核已在进行中。")
        return True
    item = {"verdict_id": int(vid), "group": group, "sender": sender,
            "status": "pending", "created_at": int(time.time())}
    items.append(item)
    _save(host, data)
    await host._reply_button_result(event, group, event.get_platform_id(), "已进入复核，请稍候。")

    rep = {"text": str(rec.get("text") or ""), "sender": sender,
           "sender_name": str(rec.get("target_name") or "")}
    rep["unattributed"] = False
    review = host._mod_review_fast(group, rep, scene="申诉复核")
    if review is None:
        review = await host._mod_review_llm(event, group, rep, [], scene="申诉复核")
    if review is None:
        item["status"] = "failed"
        _save(host, data)
        await host._reply_button_result(event, group, event.get_platform_id(), "复核暂不可用，请稍后再试。")
        return True
    if not review.get("violation"):
        await host._revoke_verdict(group, vid, operator="appeal", reason="申诉复核：未发现违规")
        item["status"] = "accepted"
        _save(host, data)
        await host._reply_button_result(event, group, event.get_platform_id(), "复核完成：原处罚已撤销，不计入前科。")
    else:
        item["status"] = "rejected"
        _save(host, data)
        await host._reply_button_result(event, group, event.get_platform_id(), "复核完成：维持原处罚。")
    return True
