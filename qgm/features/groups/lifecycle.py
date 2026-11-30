"""机器人群生命周期：入群介绍、入群登记、退群清理。"""

from __future__ import annotations

import time

from ...kernel.text import _purge_summary_text


async def send_intro(host, group: str, pid: str, event_id: str = "") -> bool:
    """发送群管功能介绍；带 event_id 时走入群事件被动消息。"""
    text = host._render(
        "msg_group_intro",
        bot_name=pid,
        group_name=(host.mod.get_group_meta(group).get("name") or group),
    )
    if not text.strip():
        host.logger.info("[入群事件] 群管自我介绍文案为空，跳过")
        return False
    try:
        api = host._get_api(pid)
        await api.send_group_message(group, text, event_id=event_id)
    except Exception as e:  # noqa: BLE001
        host.logger.warning(f"[入群事件] 群管功能介绍发送失败: {e}")
        return False
    host.logger.info(f"[入群事件] 已发送群管功能介绍: group={group} 被动={bool(event_id)}")
    return True


async def on_add(host, data, pid: str) -> None:
    """GROUP_ADD_ROBOT：机器人被拉进群。

    入群事件能直接拿到 group_openid，并可用 event_id 做被动回复。
    发送成功则标记完成；发送失败保留 pending，等首条消息兜底。
    """
    group = str(getattr(data, "group_openid", "") or "")
    event_id = str(getattr(data, "event_id", "") or "")
    if not group:
        return
    op = str(getattr(data, "op_member_openid", "") or "")
    host.logger.info(
        f"[入群事件] 机器人被加入群 {group}"
        + (f"（操作人={op[:10]}…）" if op else "")
    )

    if host._known_groups.get(group) != pid:
        host._known_groups[group] = pid
        host._save_known_groups()

    name = await host._try_fetch_group_name(group, pid)
    if name:
        host.logger.info(f"[入群事件] 已记录群名: {name}")

    if group in host._intro_done:
        host.logger.info(f"[入群事件] 本群已发过自我介绍（{host._intro_done[group]}），跳过")
        return
    # 即使事件路径不发，也要留 pending，供首条消息兜底识别。
    host._intro_pending[group] = time.time()
    host._save_intro_state()
    if not bool(host._read_config_value(("basic", "enable_group_add_intro"), default=True,
                                         legacy_keys=("enable_group_add_intro",))):
        host.logger.info("[入群事件] 群管自我介绍已关闭，交给首条消息兜底（受旧开关约束）")
        return
    if await send_intro(host, group, pid, event_id=event_id):
        host._mark_intro_done(group, "event")
    else:
        host.logger.warning(f"[入群事件] 自我介绍未发出，等本群首条消息用旧方案兜底: {group}")


def purge_enabled(host) -> bool:
    return bool(host._read_config_value(
        ("basic", "enable_group_del_purge"), default=True,
        legacy_keys=("enable_group_del_purge",),
    ))


async def on_del(host, data, pid: str) -> None:
    """GROUP_DEL_ROBOT：机器人被移出群，必要时回收群数据。"""
    group = str(getattr(data, "group_openid", "") or "")
    if not group:
        return
    op = str(getattr(data, "op_member_openid", "") or "")
    ts = getattr(data, "timestamp", "")
    host.logger.info(
        f"[退群事件] 机器人被移出群 {group}"
        + (f"（操作人={op[:10]}…）" if op else "")
        + (f" timestamp={ts}" if ts else "")
    )

    if not purge_enabled(host):
        host.logger.info(
            "[退群事件] 自动清理已关闭（basic.enable_group_del_purge），"
            "仅记录日志，不动数据"
        )
        return

    state, detail = await host._check_group_presence(group, pid)
    if state == "in":
        host.logger.warning(
            f"[退群事件] bot_state 显示机器人仍在群（{detail}），"
            f"疑似误推或已被重新拉回，本次跳过清理: {group}"
        )
        return
    host.logger.info(f"[退群事件] bot_state 校验结果：{detail}")

    summary = host._purge_group_data(
        group, pid, reason=f"机器人被移出群（操作人={op[:10] or '未知'}）"
    )
    host.logger.info(f"[退群事件] 已清理群 {group} 的数据：" + _purge_summary_text(summary))
