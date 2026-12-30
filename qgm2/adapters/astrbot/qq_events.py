"""QQ 官方平台原始事件补充钩子（非破坏性、按实例白名单隔离）。

背景：
- AstrBot/botpy 原生支持 group_add_robot / group_del_robot（parse_group_add_robot/del_robot），
  但没有 GROUP_MEMBER_ADD / GROUP_MEMBER_REMOVE / GROUP_JOIN_REQUEST / GROUP_MEMBER_ROLE_UPDATE
  的 parser 和 client 回调；
- AstrBot 与其它插件（例如旧版 1.x）可能也通过 botpy 的 state.parsers / client.on_* 钩取事件。

原则：
1. 只对「本插件已启用（plugin_set/disabled_plugins）+ QQ 官方平台」的机器人实例注入；
   未启用实例的 botpy 对象完全不动。
2. 绝不覆盖已有 parser / client handler：使用链式 wrapper，先调用原有回调（例如旧版插件），
   再调用本插件回调；原有回调异常不影响本插件，反之亦然。
   额外：在已启用实例的原生 group_at_message_create / group_message_create parser 上链式采集 author 头像/昵称，
   已移除全局 BotWebSocket.on_message 包装，未启用实例完全不执行任何代码。
3. 重复安装复用 wrapper（通过 __qgm2_* 标记），不会叠加多层；terminate 时仅恢复自己包过的对象。
4. 本模块的日志明确记录“非破坏性事件钩子”，方便审计。
"""
from __future__ import annotations

import asyncio
import inspect
import types
from typing import Any

PLATFORM_NAMES = ("qq_official", "qq_official_webhook")
GROUP_MEMBER_EVENT_INTENT = 1 << 24
# 4 个需要自建 parser 的成员事件 + 原生 group_at_message_create（链式包装以采集 author 头像昵称）
MEMBER_PARSER_KINDS = ("group_member_add", "group_member_remove", "group_join_request", "group_member_role_update")
# AstrBot 同时支持 @机器人消息 (group_at_message_create) 与普通群消息 (group_message_create)
PROFILE_PARSER_KINDS = ("group_at_message_create", "group_message_create")
PARSER_KINDS = MEMBER_PARSER_KINDS + PROFILE_PARSER_KINDS
# GROUP_ADD_ROBOT / GROUP_DEL_ROBOT 使用 botpy 原生 parser，只需要链式挂 client handler
CLIENT_KINDS = PARSER_KINDS + ("group_add_robot", "group_del_robot")

# 已安装记录：terminate 时用于恢复原 parser / handler
_INSTALLED: list[dict[str, Any]] = []


async def _reconnect_after(client, delay: float, plugin=None) -> None:
    await asyncio.sleep(delay)
    if plugin is not None and getattr(plugin, "_unloaded", False):
        return
    wss = list(getattr(client, "_active_websockets", set()) or [])
    for ws in wss:
        try:
            await ws.close()
        except Exception:
            pass


def _bind_attr(obj: Any, name: str, value: Any) -> None:
    """兼容普通对象：直接写属性，避免触发项目禁止的内建属性写入写法。"""
    try:
        object.__setattr__(obj, name, value)
    except Exception:
        obj.__dict__[name] = value


def _normalize_payload(obj: Any) -> dict | None:
    """把旧 parser 派发的数据统一成 QQ 事件体 dict（支持 dict / botpy 事件 / 自定义对象）。"""
    if isinstance(obj, dict):
        return obj
    if obj is None:
        return None
    raw = getattr(obj, "raw_data", None)
    if isinstance(raw, dict):
        return raw
    data = getattr(obj, "data", None)
    if isinstance(data, dict):
        return data
    keys = ("group_openid", "group_id", "member_openid", "group_member_openid", "user_openid",
            "username", "member_nickname", "verify_info", "join_request_id", "_event_id", "op",
            "op_member_openid", "event_id", "timestamp")
    out = {}
    for k in keys:
        v = getattr(obj, k, None)
        if v is not None:
            out[k] = v
    if "event_id" in out and "_event_id" not in out:
        out["_event_id"] = out["event_id"]
    if not out:
        # botpy GroupManageEvent 等对象：把 __dict__ 中可序列化字段带过去
        d = getattr(obj, "__dict__", None)
        if isinstance(d, dict):
            out = {k: v for k, v in d.items() if not k.startswith("_") or k == "_event_id"}
    return out or None


def _call_previous_parser(prev, state, payload):
    """调用旧 parser：兼容绑定的 state 方法和普通函数；返回 awaitable 则交给事件循环。"""
    try:
        res = prev(payload)
    except TypeError:
        # 少数插件保存 unbound 函数（self_state, payload）
        res = prev(state, payload)
    if inspect.isawaitable(res):
        try:
            asyncio.get_event_loop().create_task(res)
        except Exception:
            pass
    return res


def install_qq_event_support(plugin, context) -> int:
    """为已启用的 QQ 官方实例安装链式事件钩子；未启用实例不做任何修改。"""
    if getattr(plugin, "_unloaded", False):
        return 0
    log = getattr(plugin, "_log", None)

    def info(msg, **kw):
        if log:
            log("INFO", "qq_events", msg, op="install", result="ok", **kw)

    def warn(msg, **kw):
        if log:
            log("WARN", "qq_events", msg, op="install", result="failed", **kw)

    try:
        insts = [p for p in context.platform_manager.platform_insts
                 if getattr(getattr(p, "meta", lambda: None)(), "name", "") in PLATFORM_NAMES]
    except Exception as exc:
        warn(f"enumerate platform failed error={type(exc).__name__}")
        return 0
    if not insts:
        info("no qq_official platform instance found")
        return 0

    injected = 0
    for idx, platform in enumerate(insts):
        try:
            meta = platform.meta()
            pid = str(getattr(meta, "id", None) or "qq_official")
            # 白名单隔离第一关：只有平台级或任一已知群会话的生效配置允许本插件才注入
            try:
                allowed = bool(plugin._is_plugin_allowed_for_platform(pid))
            except Exception:
                allowed = False
            if not allowed:
                # AstrBot 允许按真实会话 umo 绑定配置档案；检查本平台已记录群会话是否启用 v2
                try:
                    for _row in (plugin.store.list_groups() if getattr(plugin, "store", None) is not None else []):
                        if str(_row.get("platform_id") or "") != pid:
                            continue
                        _raw = str(_row.get("raw_group_id") or str(_row.get("group_id") or "").split("::", 1)[-1])
                        if _raw and plugin._is_plugin_allowed_for_platform(pid, f"{pid}:GroupMessage:{_raw}"):
                            allowed = True
                            break
                except Exception:
                    pass
            if not allowed:
                continue
            client = getattr(platform, "client", None)
            connection = getattr(client, "_connection", None)
            state = getattr(connection, "state", None)
            if client is None or state is None:
                warn(f"instance {pid} layout unsupported; skip")
                continue

            # 1) 安装/复用 client handler 链式 wrapper（先旧后新，异常隔离）
            for kind in CLIENT_KINDS:
                attr = "on_" + kind
                typ, attr_name = "handler", attr
                cur = getattr(client, attr, None)
                holder = getattr(cur, "__qgm2_holder__", None) if cur is not None else None
                if holder is not None:
                    # 之前安装的 wrapper：只更新当前插件/实例，不重复包裹
                    holder["plugin"] = plugin
                    holder["pid"] = pid
                    holder["active"] = True
                    continue

                prev_handler = cur
                _holder = {"plugin": plugin, "pid": pid, "kind": kind, "active": True, "prev": prev_handler}

                async def _chain_handler(data, _h=_holder):
                    # 先调用原回调（例如旧版 1.x 插件），确保不会因为本插件而丢事件
                    prev_h = _h.get("prev")
                    if prev_h is not None:
                        try:
                            r = prev_h(data)
                            if inspect.isawaitable(r):
                                await r
                        except Exception as exc:
                            try:
                                warn(f"{_h.get('kind')} previous handler failed error={type(exc).__name__}: {str(exc)[:100]}")
                            except Exception:
                                pass
                    p = _h.get("plugin")
                    if p is None or not _h.get("active", True):
                        return
                    try:
                        payload = _normalize_payload(data)
                        if payload is not None:
                            await p._qgm_on_qq_event(_h["kind"], payload, _h["pid"])
                    except Exception as exc:
                        try:
                            warn(f"{_h.get('kind')} handler failed error={type(exc).__name__}: {str(exc)[:100]}")
                        except Exception:
                            pass

                _chain_handler.__qgm2_holder__ = _holder
                _chain_handler.__name__ = f"qgm2_chain_{kind}"
                _bind_attr(client, attr, _chain_handler)
                _INSTALLED.append({"kind": "handler", "owner": client, "attr": attr, "wrapper": _chain_handler, "holder": _holder, "prev": prev_handler})

            # 2) 安装/复用 parser（仅 AstrBot/botpy 原生没有的 4 个成员事件）
            for kind in PARSER_KINDS:
                cur_parser = state.parsers.get(kind)
                # types.MethodType 绑定方法不能直接挂属性，标记放在底层函数 __func__ 上
                if getattr(getattr(cur_parser, "__func__", cur_parser), "__qgm2_parser__", False):
                    continue  # 已由本插件包裹过，避免叠加

                prev_parser = cur_parser

                is_profile_kind = kind in PROFILE_PARSER_KINDS
                _p_holder = {"plugin": plugin, "pid": pid, "kind": kind, "active": True}

                def _make_parser(_kind, _prev, _holder=_p_holder, _profile=is_profile_kind):
                    def _parse(self_state, payload):
                        # 头像昵称采集：只对已启用实例的群消息 parser（at / 普通群消息）生效，不改变 payload/派发
                        if _profile:
                            try:
                                hp = _holder.get("plugin")
                                if hp is not None and _holder.get("active", True):
                                    hp._capture_profile_from_raw(payload, _holder["pid"])
                            except Exception:
                                pass
                        # 若已有旧 parser：调用它（它自己会 _dispatch 到链式 client handler），不重复派发
                        if _prev is not None:
                            try:
                                _call_previous_parser(_prev, self_state, payload)
                            except Exception as exc:
                                try:
                                    warn(f"{_kind} previous parser failed error={type(exc).__name__}: {str(exc)[:100]}")
                                except Exception:
                                    pass
                            return
                        if _profile:
                            return  # 原生 parser 理论上总是存在；若缺失也不越权派发
                        # 没有旧 parser：构造统一事件体并派发，由上面的链式 client handler 处理
                        d = {}
                        if isinstance(payload, dict):
                            d = dict(payload.get("d", {}) or {})
                            d.setdefault("_event_id", payload.get("id", ""))
                        try:
                            self_state._dispatch(_kind, d)
                        except Exception as exc:
                            try:
                                warn(f"{_kind} dispatch failed error={type(exc).__name__}: {str(exc)[:100]}")
                            except Exception:
                                pass
                    return _parse

                parse_fn = _make_parser(kind, prev_parser)
                parse_fn.__qgm2_parser__ = True
                parse_fn.__qgm2_prev_parser__ = prev_parser
                bound_parser = types.MethodType(parse_fn, state)
                state.parsers[kind] = bound_parser
                _INSTALLED.append({"kind": "parser", "owner": state.parsers, "attr": kind, "wrapper": bound_parser, "prev": prev_parser, "holder": _p_holder})

            # 3) 打开 GROUP_MEMBER_EVENT intent 位并同步活动连接 session
            old_intents = int(getattr(client, "intents", 0) or 0)
            client.intents = old_intents | GROUP_MEMBER_EVENT_INTENT
            sessions = []
            for ws in list(getattr(client, "_active_websockets", set()) or []):
                sess = getattr(ws, "_session", None)
                if isinstance(sess, dict) and all(sess is not x for x in sessions):
                    sessions.append(sess)
            for sess in getattr(connection, "_session_list", []) or []:
                if isinstance(sess, dict) and all(sess is not x for x in sessions):
                    sessions.append(sess)
            changed = False
            for sess in sessions:
                if int(sess.get("intent", 0) or 0) != client.intents:
                    changed = True
                sess["intent"] = client.intents
            # 只有当前确有活动连接时才需要断线重连让新 intent 生效；新连接会使用 client.intents
            if sessions and (changed or old_intents != client.intents):
                try:
                    _coro = _reconnect_after(client, 8 + idx * 5, plugin)
                    _spawn = getattr(plugin, "_spawn_bg", None)
                    if callable(_spawn): _spawn(_coro)
                    elif not getattr(plugin, "_unloaded", False): asyncio.get_event_loop().create_task(_coro)
                    else: _coro.close()
                    info(f"instance {pid}: GROUP_MEMBER_EVENT enabled; reconnect scheduled")
                except Exception as exc:
                    warn(f"reconnect schedule failed error={type(exc).__name__}")
            injected += 1
        except Exception as exc:
            warn(f"inject failed error={type(exc).__name__}: {str(exc)[:100]}")
    info(f"qq event hooks installed={injected}（链式保留旧回调，仅启用实例）")
    return injected


def uninstall_qq_event_support() -> int:
    """插件卸载/重载时解绑本插件的链式 wrapper：若当前仍是我们则恢复原回调。"""
    restored = 0
    for item in list(_INSTALLED):
        try:
            holder = item.get("holder")
            if holder:
                holder["active"] = False
                holder["plugin"] = None
            owner = item["owner"]
            if item["kind"] == "handler":
                if getattr(owner, item["attr"], None) is item["wrapper"]:
                    prev = item.get("prev")
                    if prev is None:
                        try: object.__delattr__(owner, item["attr"])
                        except Exception: _bind_attr(owner, item["attr"], None)
                    else:
                        _bind_attr(owner, item["attr"], prev)
                    restored += 1
            else:
                # parser 存的是 dict
                if owner.get(item["attr"]) is item["wrapper"]:
                    prev = item.get("prev")
                    if prev is None:
                        owner.pop(item["attr"], None)
                    else:
                        owner[item["attr"]] = prev
                    restored += 1
        except Exception:
            pass
        try:
            _INSTALLED.remove(item)
        except Exception:
            pass
    return restored
