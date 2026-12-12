"""处罚申诉：按钮回调 → 同一审核链路复核 → 误判撤销。"""

from __future__ import annotations
from ...kernel.storage import DATA_LOCK

import json
import time
from pathlib import Path

from ...integrations import button_kit
from . import basis as audit_basis

APPEAL_KEEP_DAYS = 30


class AppealStoreError(RuntimeError):
    """申诉账本读取/解析失败：必须 fail-closed，不能拿空账本覆盖。"""


def _enabled(host) -> bool:
    return bool(host._read_config_value(("appeal", "enable"), default=True,
                                         legacy_keys=("appeal_enable",)))


def _allow(host, action: str) -> bool:
    key = "allow_mute" if action == "mute" else "allow_recall"
    return bool(host._read_config_value(("appeal", key), default=True))


def _msg_id(event) -> str:
    try:
        return str(getattr(getattr(event, "message_obj", None), "message_id", "") or "")
    except Exception:
        return ""


async def _send_passive(host, event, text: str, msg_id: str = "") -> None:
    """用按钮消息的 msg_id 发被动文本；拿不到就不发，绝不占主动额度。"""
    if not msg_id or event is None:
        return
    try:
        api = host._api_for_group_or_default(
            str(event.get_group_id() or ""), str(event.get_platform_id() or "")
        )
        if api is not None:
            await api.send_group_message(str(event.get_group_id() or ""), text, msg_id=msg_id)
    except Exception as e:  # noqa: BLE001  # silent-cleanup（被动回执失败不影响结果）
        host.logger.debug(f"[申诉] 被动回执失败: {e}")


def _path(host) -> Path:
    return Path(host._plugin_data_dir()) / "appeals.json"


def _load(host) -> dict:
    p = _path(host)
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"items": []}
    except OSError as e:
        raise AppealStoreError(f"读取申诉账本失败: {e}") from e
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise AppealStoreError(f"申诉账本 JSON 损坏: {e}") from e
    if not isinstance(data, dict) or not isinstance(data.get("items", []), list):
        raise AppealStoreError("申诉账本结构无效")
    return data


def _prune(data: dict) -> dict:
    """保留 30 天；pending 不丢，避免旧账本里的复核中记录被清掉。"""
    cutoff = int(time.time()) - APPEAL_KEEP_DAYS * 86400
    items = []
    for x in data.get("items", []):
        try:
            created = int(x.get("created_at") or 0)
        except Exception:
            created = 0
        if created >= cutoff or str(x.get("status")) == "pending":
            items.append(x)
    data["items"] = items
    return data


def _save(host, data: dict) -> None:
    data = _prune(data)
    with DATA_LOCK:
        p = _path(host)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)


async def send_button(host, rec: dict, event=None) -> None:
    """用处罚消息的被动回复附带申诉按钮；没有 msg_id 就不发。"""
    action = str(rec.get("action") or "")
    if not _enabled(host):
        host.logger.info("[申诉] 未发送按钮：appeal.enable=false")
        return
    if action not in ("mute", "recall"):
        host.logger.info(f"[申诉] 未发送按钮：动作={action}，仅支持 mute/recall")
        return
    if str(rec.get("basis") or "") in ("keyword", "rule"):
        host.logger.info(f"[申诉] 未发送按钮：依据={rec.get('basis')}，纯规则命中不支持申诉")
        return
    if not rec.get("target"):
        host.logger.info(f"[申诉] 未发送按钮：记录未包含 target，verdict={rec.get('id')}")
        return
    if not _allow(host, action):
        host.logger.info(f"[申诉] 未发送按钮：appeal.allow_{action}=false")
        return
    btn = button_kit.make_button(
        "qgm-appeal", "申请复核", f"qgm:appeal:{rec.get('id')}",
        permission="everyone", unsupport_tips="QQ 版本不支持按钮",
    )
    kb = button_kit.make_keyboard([[btn]])
    try:
        mid = _msg_id(event)
        if not mid:
            host.logger.info(f"[申诉] 未发送按钮：事件没有 msg_id，verdict={rec.get('id')}")
            return
        pid = str(event.get_platform_id() or "") if event is not None else ""
        api = host._api_for_group_or_default(str(rec.get("group") or ""), pid)
        if api is None:
            host.logger.info(f"[申诉] 未发送按钮：没有可用 API，verdict={rec.get('id')}")
            return
        text = host._render("msg_appeal_prompt", record_id=rec.get("id"),
                            username=rec.get("target_name") or "")
        # 文本 msg_type=0 会显示正文但忽略 keyboard；按钮必须走 markdown 通道
        await api.send_group_message(
            str(rec.get("group") or ""), text, msg_id=mid, markdown=True, keyboard=kb
        )
    except Exception as e:  # noqa: BLE001  # silent-cleanup（被动按钮失败不影响处罚）
        host.logger.warning(f"[申诉] 申诉按钮发送失败: {e}")


async def handle_button(host, event, vid: int) -> bool:
    group = str(event.get_group_id() or "")
    sender = str(event.get_sender_id() or "")
    rec = host.mod.get_verdict(vid)
    if not _enabled(host):
        return True
    if not rec or str(rec.get("group") or "") != group:
        await _send_passive(host, event, "记录不存在或不属于本群。")
        return True
    reply_id = str(rec.get("msg_id") or "")
    if str(rec.get("target") or "") != sender:
        await _send_passive(host, event, host._render("msg_appeal_not_self"), reply_id)
        return True
    if rec.get("revoked"):
        await _send_passive(host, event, "该处罚已撤销。", reply_id)
        return True
    if str(rec.get("appeal_status") or "") in ("pending", "accepted", "rejected"):
        await _send_passive(host, event, host._render("msg_appeal_rejected"), reply_id)
        return True
    action = str(rec.get("action") or "")
    if action not in ("mute", "recall") or not _allow(host, action):
        await _send_passive(host, event, "该记录不支持复核。", reply_id)
        return True

    try:
        data = _load(host)
    except AppealStoreError as e:
        host.logger.warning(f"[申诉][失败] verdict={vid} reason=store_unreadable detail={e}")
        await _send_passive(host, event, host._render("msg_appeal_failed"), reply_id)
        return True
    items = data.setdefault("items", [])
    limit = int(host._read_config_value(("appeal", "max_per_day"), default=3))
    today = int(time.time() // 86400)
    used = sum(1 for x in items if x.get("sender") == sender and int(x.get("created_at") or 0) // 86400 == today)
    if limit > 0 and used >= limit:
        await _send_passive(host, event, host._render("msg_appeal_limit"), reply_id)
        return True
    if any(str(x.get("verdict_id")) == str(vid)
           and x.get("status") in ("pending", "accepted", "rejected") for x in items):
        await _send_passive(host, event, host._render("msg_appeal_rejected"), reply_id)
        return True
    item = {"verdict_id": int(vid), "group": group, "sender": sender,
            "status": "pending", "created_at": int(time.time()), "msg_id": reply_id or _msg_id(event)}
    items.append(item)
    _save(host, data)
    host.mod.update_verdict(vid, appeal_status="pending", appeal_at=int(time.time()))
    host.logger.info(f"[申诉][提交] group={host._group_label(group)} sender={host._member_label(group, sender)} verdict={vid}")
    await _send_passive(host, event, host._render("msg_appeal_pending", record_id=vid), reply_id)

    rep = {"text": str(rec.get("text") or ""), "sender": sender,
           "sender_name": str(rec.get("target_name") or ""), "unattributed": False}
    review = host._mod_review_fast(group, rep, scene="申诉复核", use_cache=False)
    if review is None:
        review = await host._mod_review_llm(
            event, group, rep, list(rec.get("context") or []), scene="申诉复核"
        )
    if review is None:
        item["status"] = "failed"; _save(host, data)
        host.mod.update_verdict(vid, appeal_status="failed", appeal_result="复核不可用")
        host.logger.warning(f"[申诉][失败] verdict={vid} reason=review_unavailable")
        await _send_passive(host, event, host._render("msg_appeal_failed"), reply_id)
        return True
    if not review.get("violation"):
        await host._revoke_verdict(group, vid, operator="appeal", reason="申诉复核：未发现违规")
        item["status"] = "accepted"; _save(host, data)
        host.mod.update_verdict(vid, appeal_status="accepted", appeal_result="复核未发现违规")
        host.logger.info(f"[申诉][接受] verdict={vid} action={action}")
        await _send_passive(host, event, host._render("msg_appeal_accepted", record_id=vid), reply_id)
    else:
        item["status"] = "rejected"; _save(host, data)
        host.mod.update_verdict(vid, appeal_status="rejected", appeal_result=str(review.get("reason") or "维持原处罚"))
        host.logger.info(f"[申诉][拒绝] verdict={vid} action={action}")
        detail = audit_basis.basis_detail(host, group, review)
        await _send_passive(host, event, host._render("msg_appeal_rejected", record_id=vid, basis_detail=detail), reply_id)
    return True


def list_text(host, group: str = "", limit: int = 20) -> str:
    """管理员查看当前群最近申诉记录。"""
    try:
        all_items = _load(host).get("items", [])
    except AppealStoreError:
        return "申诉账本读取失败，请检查 appeals.json。"
    if group:
        all_items = [x for x in all_items if str(x.get("group") or "") == group]
    items = all_items[-max(1, int(limit)):]
    if not items:
        return "暂无申诉记录。"
    labels = {"pending": "复核中", "accepted": "通过·已撤销",
              "rejected": "维持", "failed": "复核不可用"}
    lines = []
    for x in reversed(items):
        lines.append(
            f"#{x.get('verdict_id')} {labels.get(str(x.get('status')), x.get('status'))} "
            f"group={host._group_label(str(x.get('group') or ''))} sender={host._member_label(str(x.get('group') or ''), str(x.get('sender') or ''))}"
        )
    return "最近申诉：\n" + "\n".join(lines)
