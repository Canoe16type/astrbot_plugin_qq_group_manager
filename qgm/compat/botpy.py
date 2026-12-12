"""AstrBot / botpy 兼容补丁。

只做宿主版本适配，不改 AstrBot 源码；patch 失败时插件其余功能继续运行。
"""

from __future__ import annotations

import inspect


def patch_botpy_quote_fields(logger) -> None:
    """Monkey-patch botpy 消息类，补齐 QQ 官方群消息事件里的引用字段。

    背景：QQ 官方群消息事件中，引用消息（message_type=103）的被引用消息
    ID 位于 msg_elements[0].msg_idx（REFIDX 格式），原文位于
    msg_elements[0].content，引用索引在 message_scene.ext（ref_msg_idx）。
    但 botpy 的 BaseMessage/GroupMessage 的 __slots__ 不含 message_type /
    msg_elements / message_scene，构造时这些字段被直接丢弃，导致 AstrBot
    qq_official 适配器无法识别引用消息、永远不生成 Reply 组件。

    类已定义后无法真正扩展 __slots__，因此采用“原始 payload 外置存储 +
    __getattr__ 兜底”：构造时把完整 payload 存进 id() 索引的 dict，
    适配器访问缺失字段时从 payload 返回。patch 失败不影响插件其余功能。
    """
    try:
        import botpy.message as _botpy_message

        base = _botpy_message.BaseMessage
        if getattr(base, "_qq_group_manager_quote_patched", False):
            return
        try:
            params = list(inspect.signature(base.__init__).parameters)
            if params[:4] != ["self", "api", "event_id", "data"] or len(params) != 4:
                logger.warning(
                    f"[compat] botpy BaseMessage.__init__ 签名不匹配，跳过引用补丁: {params}"
                )
                return
        except (TypeError, ValueError):
            logger.warning("[compat] 无法读取 botpy BaseMessage.__init__ 签名，跳过引用补丁")
            return

        # botpy 消息类用 __slots__ 且未含 __weakref__，实例不能 weakref；
        # 用 id() 索引 + FIFO 上限，读取时校验 self.id 防止 id 复用误读。
        _extra_by_id: dict[int, dict] = {}
        _MAX_EXTRA = 2000
        base._qq_group_manager_quote_data = _extra_by_id

        _orig_init = base.__init__

        def _patched_init(self, api, event_id, data):
            _orig_init(self, api, event_id, data)
            try:
                if isinstance(data, dict):
                    _extra_by_id[id(self)] = data
                    if len(_extra_by_id) > _MAX_EXTRA:
                        for _k in list(_extra_by_id)[: len(_extra_by_id) - _MAX_EXTRA]:
                            del _extra_by_id[_k]
            except Exception:
                # noqa: BLE001  # silent-cleanup —— 降级兜底，不影响主流程
                pass

        base.__init__ = _patched_init

        def _patched_getattr(self, name):
            if name in ("message_type", "msg_elements", "message_scene"):
                data = _extra_by_id.get(id(self))
                if isinstance(data, dict) and data.get("id") == getattr(self, "id", None):
                    return data.get(name)
                return None
            raise AttributeError(name)

        base.__getattr__ = _patched_getattr
        base._qq_group_manager_quote_patched = True
    except Exception as e:  # pragma: no cover
        logger.warning(f"botpy 引用字段 patch 失败（引用撤回可能不可用）: {e}")
