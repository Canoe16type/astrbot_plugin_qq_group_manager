""""/群管" 命令组实现。

main.py 保留 AstrBot 命令装饰器和签名，只把调用转发到这里的 _impl_* 方法。
这样可以保证 AstrBot 的命令组注册不变，同时避免入口文件无限膨胀。"""
from __future__ import annotations
from ...core.timeutil import now_local
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, MessageChain
from astrbot.api.message_components import Image, Plain
from ...core.selfcheck import run_selfcheck, run_repair
from ...core.storage import SQLiteStore
from ...adapters.astrbot.qq_api import QQAPIError
from ...adapters.astrbot.events import extract_quote
from ...core.members import MemberService
from ...core.media_ingest import collect_media_text
from ...core.media_download import download_media
from ...core.backup import backup_sqlite, list_backups, restore_sqlite
from ...core import rule_templates, categories
from ...core.common import (
    member_display_name,
    PLUGIN_VERSION, _format_at, _format_verify_info, _format_selfcheck, short_openid,
)

ALLOWED_SETTINGS = {"log_level": str, "enable_test_mode": bool}


class CommandImpls:
    """类 CommandImpls：command_impls 模块的数据/业务对象。"""
    async def _impl_cmd_help(self, event: AstrMessageEvent):
        """中文说明：命令：显示 /群管 帮助说明和可用子命令。"""
        if self.store is not None:
            try:
                gid = self._event_gid(event)
                variables = {'user': str(event.get_sender_name() or ''), 'group': gid, 'bot_name': ''}
                used = await self.send_template(event, 'msg_help', variables)
                if used and self.store:
                        self.store.audit('INFO', 'templates', f'send msg_help format={used}')
            except Exception as exc:
                try:
                    self._log('WARN', 'template', f'msg_help send failed error={type(exc).__name__}', op='help', result='fallback')
                except Exception:
                    pass
            else:
                return
        yield event.plain_result('QQ官机群管理（/群管 指令组）\n【审核】/群管 举报（引用消息）｜审核 状态｜审核 试跑 开|关｜审核 测试 <文本>｜审核 自我介绍\n【处罚】禁言 <@/openid> [分钟]｜禁言 名单｜解除 <@/openid>｜撤回 <消息ID>｜踢人 <@/openid> [理由]｜撤销 <处罚ID> [理由]\n【审批】入群申请｜通过 <openid>｜拒绝 <openid> [理由]｜自动审批 列表\n【群规/词库】群规 列表|添加|设置|启用|停用|删除|清空|模板｜词库 列表|添加|启用|停用|重命名|测试|导出\n【成员】成员 列表|查|改名|备注|删除|退群|清理｜管理登记 [列表|取消]\n【记录/申诉】记录 判定|禁言|撤回|踢人|我的|详情 <id>|汇总｜申诉 <判定ID> [理由]｜申诉列表\n【系统】状态 [群|群名|修复|日报]｜自检｜设置｜模板｜模板发送｜备份 创建|列表|恢复｜群信息')
    async def _impl_cmd_status(self, event: AstrMessageEvent, *raw_args):
        """中文说明：命令：查看插件运行状态（版本、数据库、模型、缓存等）。"""
        _all = [str(x) for x in raw_args if str(x or "").strip()]
        a = _all[0] if _all else ""; b = _all[1] if len(_all) > 1 else ""
        sub = str(a or "").strip()
        checks = run_selfcheck(self.store, self.data_dir)
        bad = [c for c in checks if c.get("status") != "ok"]
        if sub == "自检":
            if not self._is_admin(event):
                yield event.plain_result("仅管理员可以执行自检。"); return
            yield event.plain_result(_format_selfcheck(checks)); return
        if sub in {"群", "群名"}:
            if self.store is None:
                yield event.plain_result("SQLite 不可用，当前为维护模式。"); return
            gid = self._event_gid(event)
            row = self.store.get_group(gid) or {}
            client = self._qq_client_for_event(event)
            if sub == "群名" and client is not None:
                try:
                    info = await client.get_group_info(gid)
                    name = str(info.get("group_name") or "")
                    if name:
                        self.store.set_group_remote_name(gid, name)
                        row = self.store.get_group(gid) or row
                except QQAPIError as exc:
                    self._log_event_error(event, "qq_api", exc, op="cmd_status")
                    yield event.plain_result(f"刷新群名失败：{exc.code} {exc.message}"); return
                except Exception as exc:
                    yield event.plain_result(f"刷新群名失败：{type(exc).__name__}"); return
            ov = self.stats.group_overview(gid) if self.stats else {}
            yield event.plain_result(
                f"群 ID：{gid}\n群名：{row.get('remote_name') or '-'}\n备注：{row.get('alias') or '-'}\n"
                f"启用：{'是' if row.get('enabled', 1) else '否'}｜平台：{row.get('platform_id') or '-'}\n"
                f"成员：{ov.get('members', 0)}（在群 {ov.get('active_members', 0)}）\n"
                f"规则：{ov.get('rules', 0)}｜判定：{ov.get('verdicts', 0)}（违规 {ov.get('violations', 0)}）｜待审批：{ov.get('pending_approvals', 0)}"
            ); return
        if sub in {"修复", "一键修复", "repair"}:
            if not self._is_admin(event):
                yield event.plain_result("仅管理员可以执行数据修复。"); return
            if self.store is None:
                yield event.plain_result("SQLite 不可用，当前为维护模式。"); return
            res = run_repair(self.store, self.data_dir, log_buffer=getattr(self, "log_buffer", None),
                             day_log=getattr(self, "day_log", None), evidence=getattr(self, "evidence", None))
            self.store.audit("INFO", "maintenance", f"repair ok={res.get('ok')} actions={len(res.get('actions') or [])}")
            lines = ["一键修复结果：" + ("完成" if res.get("ok") else "存在问题")]
            for a in res.get("actions") or []:
                lines.append(("[OK] " if a.get("ok") else "[!] ") + str(a.get("name")) + (f"：{a.get('detail')}" if a.get("detail") else ""))
            after = res.get("after") or []
            ok_n = sum(1 for c in after if c.get("status") == "ok")
            lines.append(f"修复后自检：{ok_n}/{len(after)} 通过")
            for c in after:
                if c.get("status") != "ok":
                    lines.append(f"[{str(c.get('status')).upper()}] {c.get('title')}：{c.get('detail')}")
            yield event.plain_result("\n".join(lines)); return
        if sub == "日报":
            if self.store is None:
                yield event.plain_result("SQLite 不可用，当前为维护模式。"); return
            gid = self._event_gid(event)
            w = self.stats.window_stats(1, gid) if self.stats else {}
            today = self.store.count_verdicts_today(gid)
            yield event.plain_result(
                f"【今日数据】{now_local().strftime('%Y-%m-%d')}\n"
                f"判定 {w.get('verdicts', 0)} 次（违规 {w.get('violations', 0)}）｜处罚 {w.get('penalties', 0)} 次\n"
                f"今日判定明细：总计 {today.get('total', 0)}，违规 {today.get('violation', 0)}，正常 {today.get('normal', 0)}"
            ); return
        yield event.plain_result(
            f"QQ官机群管理 {PLUGIN_VERSION}\n"
            f"Python {sys.version_info.major}.{sys.version_info.minor}\n"
            f"SQLite：{'可用' if self.store else '不可用（维护模式）'}\n"
            f"自检：{len(checks) - len(bad)}/{len(checks)} 通过\n"
            "用法：/群管 状态 [群|群名|一键修复|日报|自检]"
        )
    async def _impl_cmd_selfcheck(self, event: AstrMessageEvent):
        """中文说明：命令：执行自检并返回检查结果；可选一键修复。"""
        if not self._is_admin(event):
            _m = await self._report_send(event, "msg_not_admin", {}, "仅管理员可以执行自检。")
            if _m: yield _m
            return
        checks = run_selfcheck(self.store, self.data_dir)
        yield event.plain_result(_format_selfcheck(checks))
    async def _impl_cmd_settings(self, event: AstrMessageEvent, *args: str):
        """中文说明：命令：查看或修改群/全局设置项。"""
        if not self._is_admin(event):
            _m = await self._report_send(event, "msg_not_admin", {}, "仅管理员可以修改设置。")
            if _m: yield _m
            return
        if not args:
            current = self._settings()
            yield event.plain_result(
                "当前设置：\n"
                f"log_level = {current.get('log_level')}\n"
                f"enable_test_mode = {current.get('enable_test_mode')}"
            )
            return
        if len(args) < 2:
            yield event.plain_result("用法：/群管 设置 <键> <值>")
            return
        key, raw = args[0], " ".join(args[1:])
        if key not in ALLOWED_SETTINGS:
            yield event.plain_result(f"未知设置项：{key}")
            return
        if self.store is None:
            yield event.plain_result("SQLite 不可用，当前为维护模式。")
            return
        try:
            if ALLOWED_SETTINGS[key] is bool:
                value: object = raw.strip().lower() in ("1", "true", "yes", "on")
            else:
                value = raw.strip()
            self.store.set_setting(key, value)
            self.store.audit("INFO", "settings", f"update {key}")
            yield event.plain_result(f"已保存：{key} = {value}")
        except Exception as exc:
            yield event.plain_result(f"保存失败：{type(exc).__name__}")
    async def _impl_cmd_templates(self, event: AstrMessageEvent, *raw_args):
        """中文说明：命令：列出可用消息模板及当前内容。"""
        args = [str(x) for x in raw_args if str(x or "").strip()]
        if self.store is None:
            yield event.plain_result('SQLite 不可用，当前为维护模式。')
        else:
            if not args or args[0] == '列表':
                group_id = self._event_gid(event)
                rows = self.store.list_templates(group_id)
                lines = ['2.0 模板列表（前 20 项）：']
                for row in rows[:20]:
                    lines.append(f"{row['key']} [{row['type']}] scope={row['scope']}")
                lines.append(f'共 {len(rows)} 个模板键')
                yield event.plain_result('\n'.join(lines))
            else:
                key = args[0]
                try:
                    row = self.store.resolve_template(key, self._event_gid(event))
                    yield event.plain_result(f"{key} [{row['type']}] scope={row['scope']}\n{row['content']}")
                except KeyError:
                    yield event.plain_result(f'未知模板键：{key}')
    async def _impl_cmd_template_set(self, event: AstrMessageEvent, *args: str):
        """中文说明：命令：设置某个消息模板的内容或类型。"""
        if not self._is_admin(event):
            _m = await self._report_send(event, "msg_not_admin", {}, "仅管理员可以修改模板。")
            if _m: yield _m
            return
        if self.store is None:
            yield event.plain_result("SQLite 不可用，当前为维护模式。")
            return
        if len(args) < 3:
            yield event.plain_result("用法：/群管 模板设置 <key> <text|markdown|image> <内容>")
            return
        key, kind, content = args[0], args[1], " ".join(args[2:])
        try:
            row = self.store.set_template("group", key, kind, content, group_id=self._event_gid(event))
            self.store.audit("INFO", "templates", f"set group template {key} type={kind}")
            yield event.plain_result(f"已保存本群模板：{key} [{row['type']}]")
        except Exception as exc:
            yield event.plain_result(f"保存失败：{type(exc).__name__}")
    async def _impl_cmd_approval(self, event: AstrMessageEvent, *args):
        """命令：/群管 审批 [页码|全部 [页码]|通过 <目标>|拒绝 <目标> [理由]]。"""
        from ...core.common import member_display_name
        if not self._is_admin(event):
            _m = await self._report_send(event, "msg_not_admin", {}, "仅管理员可以审批。")
            if _m: yield _m
            return
        if not self._feature_on("enable_approval"):
            yield event.plain_result("入群审批功能已在全局设置中关闭。"); return
        args = [str(x) for x in args if str(x).strip()]
        sub = args[0] if args else ""
        low = sub.lower()
        # 处理：通过 / 拒绝（兼容别名）
        if sub in {"通过", "同意", "同意通过", "approve", "过"} or low in {"approve", "ok"}:
            target = args[1] if len(args) > 1 else ""
            if not target:
                yield event.plain_result("用法：/群管 审批 通过 <序号|@成员|openid|昵称>"); return
            async for _item in self._impl_cmd_approve(event, target):
                yield _item
            return
        if sub in {"拒绝", "驳回", "reject", "拒", "no"} or low in {"reject", "deny"}:
            target = args[1] if len(args) > 1 else ""
            if not target:
                yield event.plain_result("用法：/群管 审批 拒绝 <序号|@成员|openid|昵称> [理由]"); return
            reason = args[2:]
            async for _item in self._impl_cmd_reject(event, target, *reason):
                yield _item
            return
        # 列表 / 全部 [页码]
        all_groups = (sub in {"全部", "all"} or low == "all")
        page_tokens = args[1:] if all_groups else args
        page = 1; per = 10
        for tok in page_tokens:
            if str(tok).isdigit(): page = max(1, int(tok)); break
        gid = self._event_gid(event)
        items = []  # [(uid, name, verify, group_label, jrid)]
        if all_groups:
            try:
                groups = self.store.list_groups() if self.store else []
            except Exception:
                groups = []
            for g in groups:
                g_id = str(g.get("group_id") or ""); g_name = str(g.get("remote_name") or g.get("alias") or g_id)
                # 优先本地待处理，再尝试 QQ 当前接口
                rows_local = []
                try: rows_local = self.store.list_join_requests(g_id, "pending") if self.store else []
                except Exception: rows_local = []
                if rows_local:
                    for r in rows_local:
                        uid = str(r.get("member_openid") or "")
                        nm = member_display_name({"username": r.get("username")}, uid)
                        items.append((uid, nm, str(r.get("verify_info") or ""), g_name, ""))
                else:
                    try:
                        cli = self._qq_client_for_group(g_id)
                        if cli is not None:
                            data = await cli.get_join_requests(g_id, limit=50)
                            for r in self._normalize_join_rows(data):
                                uid = str(r.get("member_openid") or r.get("openid") or "")
                                nm = str(r.get("username") or r.get("nickname") or "") or uid
                                items.append((uid, nm, str(r.get("verify_info") or ""), g_name, str(r.get("join_request_id") or "")))
                    except Exception:
                        pass
        else:
            cli = self._qq_client_for_event(event)
            if cli is None:
                yield event.plain_result("无法获取 QQ 官机凭据，请检查 AstrBot 平台配置。"); return
            try:
                data = await cli.get_join_requests(gid, limit=50)
                for r in self._normalize_join_rows(data):
                    uid = str(r.get("member_openid") or r.get("openid") or "")
                    nm = str(r.get("username") or r.get("nickname") or "") or uid
                    items.append((uid, nm, str(r.get("verify_info") or ""), "", str(r.get("join_request_id") or "")))
            except Exception as exc:
                yield event.plain_result(f"拉取入群申请失败：{type(exc).__name__}"); return
        if not items:
            yield event.plain_result("当前没有待处理的入群申请。"); return
        total_pages = max(1, (len(items) + per - 1) // per)
        page = min(page, total_pages)
        chunk = items[(page - 1) * per: page * per]
        scope = "全部群" if all_groups else "本群"
        lines = [f"待处理入群申请（{scope}，共 {len(items)} 条，第 {page}/{total_pages} 页）："]
        base_no = (page - 1) * per
        for i, (uid, nm, verify, gname, _jrid) in enumerate(chunk, 1):
            idx = base_no + i
            extra = f"｜群：{gname}" if gname else ""
            vtxt = f"｜验证信息：{verify[:40]}" if verify else ""
            lines.append(f"{idx}. {nm}（{uid}）{vtxt}{extra}")
        lines.append("处理：/群管 审批 通过 <序号> ｜ /群管 审批 拒绝 <序号> [理由]")
        if total_pages > 1:
            lines.append("翻页：/群管 审批 <页码>" + ("（或 /群管 审批 全部 <页码>）" if all_groups else ""))
        yield event.plain_result("\n".join(lines))

    @staticmethod
    def _normalize_join_rows(data):
        if isinstance(data, list): rows = data
        elif isinstance(data, dict): rows = data.get("requests") or data.get("list") or data.get("data") or []
        else: rows = []
        return [r for r in rows if isinstance(r, dict)]

    async def _impl_cmd_approve(self, event: AstrMessageEvent, member_openid: str = ""):
        """中文说明：命令：通过指定成员的入群申请（必须携带 join_request_id）。"""
        if not self._is_admin(event):
            _m = await self._report_send(event, "msg_not_admin", {}, "仅管理员可以审批。")
            if _m: yield _m
            return
        if not self._feature_on("enable_approval"):
            yield event.plain_result("入群审批功能已在全局设置中关闭。"); return
        if not member_openid:
            yield event.plain_result("用法：/群管 通过 <openid/序号>")
            return
        member_openid = await self._resolve_approval_target(event, member_openid)
        if member_openid == "__INVALID_INDEX__":
            _m = await self._report_send(event, "msg_request_index_invalid", {}, "序号无效，请用 /群管 入群申请 查看当前待处理列表")
            if _m: yield _m
            return
        client = self._qq_client_for_event(event)
        if client is None:
            yield event.plain_result("无法获取 QQ 官机凭据，请检查 AstrBot 平台配置。")
            return
        try:
            _jrid = await self._resolve_join_request_id(self._event_gid(event), member_openid, client)
            if not _jrid:
                yield event.plain_result("审批失败：缺少 join_request_id，请让申请人重新提交申请。"); return
            await client.approval_join_request(self._event_gid(event), member_openid, approve=True, join_request_id=_jrid)
            if self.store:
                self.store.audit("INFO", "approval", f"approve member_tail={member_openid[-6:]}")
            await self._send_client_template(client, self._event_gid(event), "msg_approve_success",
                                             {"user": member_openid[-6:], "group": self._event_gid(event), "action": "通过"})
            yield event.plain_result("已通过入群申请。")
        except QQAPIError as exc:
            self._log_event_error(event, "qq_api", exc, op="cmd_approve")
            _m = await self._report_send(event, "msg_approve_failed", {"错误信息": f"{exc.code} {exc.message}", "error": f"{exc.code} {exc.message}"}, f"审批失败：{exc.code} {exc.message}")
            if _m: yield _m
    async def _impl_cmd_reject(self, event: AstrMessageEvent, member_openid: str = "", *reason: str):
        """中文说明：命令：拒绝指定成员的入群申请并记录原因。"""
        if not self._is_admin(event):
            _m = await self._report_send(event, "msg_not_admin", {}, "仅管理员可以审批。")
            if _m: yield _m
            return
        if not self._feature_on("enable_approval"):
            yield event.plain_result("入群审批功能已在全局设置中关闭。"); return
        if not member_openid:
            yield event.plain_result("用法：/群管 拒绝 <openid/序号> [原因]")
            return
        member_openid = await self._resolve_approval_target(event, member_openid)
        if member_openid == "__INVALID_INDEX__":
            _m = await self._report_send(event, "msg_request_index_invalid", {}, "序号无效，请用 /群管 入群申请 查看当前待处理列表")
            if _m: yield _m
            return
        client = self._qq_client_for_event(event)
        if client is None:
            yield event.plain_result("无法获取 QQ 官机凭据，请检查 AstrBot 平台配置。")
            return
        try:
            _jrid = await self._resolve_join_request_id(self._event_gid(event), member_openid, client)
            if not _jrid:
                yield event.plain_result("审批失败：缺少 join_request_id，请让申请人重新提交申请。"); return
            await client.approval_join_request(self._event_gid(event), member_openid, approve=False,
                                                reject_reason=" ".join(reason), join_request_id=_jrid)
            if self.store:
                self.store.audit("INFO", "approval", f"reject member_tail={member_openid[-6:]}")
            await self._send_client_template(client, self._event_gid(event), "msg_reject_success",
                                             {"user": member_openid[-6:], "group": self._event_gid(event), "action": "拒绝", "reason": " ".join(reason)})
            yield event.plain_result("已拒绝入群申请。")
        except QQAPIError as exc:
            self._log_event_error(event, "qq_api", exc, op="cmd_reject")
            _m = await self._report_send(event, "msg_approve_failed", {"错误信息": f"{exc.code} {exc.message}", "error": f"{exc.code} {exc.message}"}, f"审批失败：{exc.code} {exc.message}")
            if _m: yield _m
    async def _impl_cmd_mute(self, event: AstrMessageEvent, member_openid: str = "", minutes=10, reason: str = ""):
        """中文说明：命令：禁言目标成员，支持解析 @/openid/昵称与时长参数。"""
        if not self._is_admin(event):
            _m = await self._report_send(event, "msg_not_admin", {}, "仅管理员可以禁言。")
            if _m: yield _m
            return
        if member_openid in {"名单", "列表", "list"}:
            if self.store is None:
                yield event.plain_result("SQLite 不可用，当前为维护模式。"); return
            rows = [r for r in self.store.list_penalties(self._event_gid(event), "active") if r.get("action_type") == "mute"]
            if not rows:
                _m = await self._report_send(event, "msg_mute_list_empty", {}, "当前没有生效中的禁言记录。")
                if _m: yield _m
                return
            _gid = self._event_gid(event)
            _lines = []
            for r in rows[:20]:
                _uid = str(r.get("user_id") or "")
                _mem = None
                try: _mem = self.store.get_member(_gid, _uid)
                except Exception: _mem = None
                from ...core.common import member_display_name
                _who = member_display_name(_mem, _uid)
                _lines.append(f"#{r['id']} {_who} {r.get('reason') or '-'} verdict={r.get('verdict_id') or 0}")
            lines = _lines
            _m = await self._report_send(event, "msg_mute_list", {"列表": "\n".join(lines)}, "生效中的禁言记录：\n" + "\n".join(lines))
            if _m: yield _m
            return
        if not self._feature_on("enable_mute"):
            yield event.plain_result("禁言功能已在全局设置中关闭。"); return
        gid = self._event_gid(event)
        if not member_openid and not self._extract_mentions(event):
            _m = await self._report_send(event, "msg_mute_need_at", {}, "用法：/群管 禁言 @成员 <1-43200分钟>")
            if _m: yield _m
            return
        member_openid, _merr = self._resolve_member(event, gid, member_openid)
        if not member_openid:
            yield event.plain_result(_merr or "无法解析成员，请 @成员 或填写 openid。"); return
        if minutes is None:
            _m = await self._report_send(event, "msg_duration_invalid", {}, "禁言时长格式无效，请用 1分钟 / 1m / 60s / 1小时 或纯数字分钟。")
            if _m: yield _m
            return
        try:
            minutes = int(minutes)
        except Exception:
            minutes = 0
        if minutes <= 0 or minutes > 43200:
            _m = await self._report_send(event, "msg_duration_invalid", {}, "禁言时长需在 1–43200 分钟之间")
            if _m: yield _m
            return
        if str(event.get_sender_id() or "") == member_openid:
            _m = await self._report_send(event, "msg_mute_self", {}, "不能禁言自己哦")
            if _m: yield _m
            return
        client = self._qq_client_for_event(event)
        if client is None:
            yield event.plain_result("无法获取 QQ 官机凭据，请检查 AstrBot 平台配置。")
            return
        expire = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
        try:
            await client.restrict_chat_setting(self._event_gid(event), member_openid, op="add", mute_expire_at=expire)
            if self.store: self.store.audit("INFO", "mute", f"mute tail={member_openid[-6:]} minutes={minutes}")
            if self.penalties: self.penalties.record(self._event_gid(event), member_openid, "mute", reason=f"{minutes}min · {str(reason or '').strip() or self._settings().get('default_mute_reason') or '违反群规'}", verdict_id=0)
            _reason_txt = str(reason or "").strip() or str(self._settings().get("default_mute_reason") or "违反群规")
            _vars = {"_uid": member_openid, "group": self._event_gid(event),
                     "duration": minutes, "duration_text": f"{minutes} 分钟", "reason": _reason_txt}
            _mem = None
            try: _mem = self.store.get_member(self._event_gid(event), member_openid) if self.store else None
            except Exception: _mem = None
            # 由 _inject_member_vars 统一补齐成员昵称/@成员与头像
            _m = await self._report_send(event, "msg_mute_success", _vars, f"已禁言 {minutes} 分钟。")
            if _m: yield _m
        except QQAPIError as exc:
            self._log_event_error(event, "qq_api", exc, op="cmd_mute")
            _m = await self._report_send(event, "msg_mute_failed", {"错误信息": f"{exc.code} {exc.message}", "error": f"{exc.code} {exc.message}"}, f"禁言失败：{exc.code} {exc.message}")
            if _m: yield _m
    async def _impl_cmd_unmute(self, event: AstrMessageEvent, member_openid: str = ""):
        """中文说明：命令：解除目标成员的生效禁言。"""
        if not self._is_admin(event):
            _m = await self._report_send(event, "msg_not_admin", {}, "仅管理员可以解除禁言。")
            if _m: yield _m
            return
        gid = self._event_gid(event)
        if not member_openid and not self._extract_mentions(event):
            yield event.plain_result("用法：/群管 解除 @成员")
            return
        member_openid, _merr = self._resolve_member(event, gid, member_openid)
        if not member_openid:
            yield event.plain_result(_merr or "无法解析成员，请 @成员 或填写 openid。"); return
        client = self._qq_client_for_event(event)
        if client is None:
            yield event.plain_result("无法获取 QQ 官机凭据，请检查 AstrBot 平台配置。")
            return
        try:
            await client.restrict_chat_setting(self._event_gid(event), member_openid, op="del")
            if self.store: self.store.audit("INFO", "mute", f"unmute tail={member_openid[-6:]}")
            _m = await self._report_send(event, "msg_unmute_success", {"_uid": member_openid, "group": self._event_gid(event)}, "已解除禁言。")
            if _m: yield _m
        except QQAPIError as exc:
            self._log_event_error(event, "qq_api", exc, op="cmd_unmute")
            _m = await self._report_send(event, "msg_api_error", {"错误信息": f"{exc.code} {exc.message}", "error": f"{exc.code} {exc.message}"}, f"解除失败：{exc.code} {exc.message}")
            if _m: yield _m
    async def _impl_cmd_recall(self, event: AstrMessageEvent, message_id: str = ""):
        """中文说明：命令：撤回指定消息或最近消息。"""
        if not self._is_admin(event):
            _m = await self._report_send(event, "msg_not_admin", {}, "仅管理员可以撤回消息。")
            if _m: yield _m
            return
        if not self._feature_on("enable_recall"):
            _m = await self._report_send(event, "msg_recall_disabled", {}, "撤回功能已在全局设置中关闭。")
            if _m: yield _m
            return
        if not event.get_group_id():
            _m = await self._report_send(event, "msg_recall_group_only", {}, "撤回功能仅支持群聊场景")
            if _m: yield _m
            return
        if not message_id:
            quote = extract_quote(event)
            if quote.quoted:
                target = self._resolve_quoted_target(event, quote)
                message_id = str(target.get("message_id") or "")
                if not message_id or message_id.startswith(("REFIDX", "TMP_")):
                    _m = await self._report_send(event, "msg_recall_timeout", {}, "撤回失败：引用消息已过期或无法定位，无法撤回")
                    if _m: yield _m
                    return
            else:
                _m = await self._report_send(event, "msg_recall_need_quote", {}, "请回复要撤回的消息再发送 /群管 撤回，或附带消息 ID")
                if _m: yield _m
                return
        if message_id and (len(message_id) > 128 or not re.match(r"^[A-Za-z0-9_\-]+$", message_id)):
            _m = await self._report_send(event, "msg_recall_invalid_id", {}, "消息 ID 格式无效")
            if _m: yield _m
            return
        client = self._qq_client_for_event(event)
        if client is None:
            yield event.plain_result("无法获取 QQ 官机凭据，请检查 AstrBot 平台配置。")
            return
        try:
            await client.delete_message(self._event_gid(event), message_id)
            if self.store: self.store.audit("INFO", "recall", f"recall id_tail={message_id[-6:]}")
            if self.penalties:
                self.penalties.record(self._event_gid(event), "", "recall", target_id=message_id)
                self.store.trim_penalties_by_type(self._event_gid(event), "recall", int(self._settings().get("recall_history_max_per_group") or 0))
            _m = await self._report_send(event, "msg_recall_ok", {}, "已撤回消息。")
            if _m: yield _m
        except QQAPIError as exc:
            self._log_event_error(event, "qq_api", exc, op="cmd_recall")
            if str(exc.code) in {"40103011", "40103012"}:
                _m = await self._report_send(event, "msg_recall_no_perm", {}, f"撤回失败：{exc.code} {exc.message}")
            else:
                _m = await self._report_send(event, "msg_recall_failed", {"错误信息": f"{exc.code} {exc.message}", "error": f"{exc.code} {exc.message}"}, f"撤回失败：{exc.code} {exc.message}")
            if _m: yield _m
    async def _impl_cmd_kick(self, event: AstrMessageEvent, *openids: str):
        """中文说明：命令：将目标成员移出群聊。"""
        if not self._is_admin(event):
            _m = await self._report_send(event, "msg_not_admin", {}, "仅管理员可以踢人。")
            if _m: yield _m
            return
        if not openids:
            _m = await self._report_send(event, "msg_kick_usage", {}, "用法：/群管 踢人 <openid> [openid...]（最多 20）")
            if _m: yield _m
            return
        if len(openids) > 20:
            _m = await self._report_send(event, "msg_kick_too_many", {"最大数量": 20, "max": 20}, "单次最多移除 20 人，请分批操作。")
            if _m: yield _m
            return
        gid = self._event_gid(event)
        resolved: list[str] = []; errs: list[str] = []
        for tok in openids:
            oid, err = self._resolve_member(event, gid, tok)
            if oid and oid not in resolved:
                resolved.append(oid)
            elif err:
                errs.append(err)
        if not resolved:
            for m in self._extract_mentions(event):
                if m["id"] not in resolved:
                    resolved.append(m["id"])
        if not resolved:
            _m = await self._report_send(event, "msg_kick_usage", {}, "用法：/群管 踢人 @成员 [@成员...]（最多 20）")
            if _m: yield _m
            if errs: yield event.plain_result("；".join(errs[:3]))
            return
        ids = resolved[:20]
        client = self._qq_client_for_event(event)
        if client is None:
            yield event.plain_result("无法获取 QQ 官机凭据，请检查 AstrBot 平台配置。")
            return
        try:
            res = await client.batch_remove_members(gid, ids)
            if self.store: self.store.audit("INFO", "kick", f"kick count={len(ids)}")
            if self.penalties:
                for oid in ids: self.penalties.record(self._event_gid(event), oid, "kick")
            from ...core.common import member_display_name as _md
            _knames = []
            for _x in ids:
                _km = None
                try: _km = self.store.get_member(gid, _x)
                except Exception: _km = None
                _knames.append(_md(_km, _x))
            _m = await self._report_send(event, "msg_kick_success", {"成员列表": "、".join(_knames), "编号": 0, "names": "、".join(_knames)}, f"已提交移除：{len(ids)} 人。")
            if _m: yield _m
        except QQAPIError as exc:
            self._log_event_error(event, "qq_api", exc, op="cmd_kick")
            if str(exc.code) == "40103012":
                _m = await self._report_send(event, "msg_kick_perm_owner", {}, f"移除失败：{exc.code} {exc.message}")
            elif str(exc.code) == "40103011":
                _m = await self._report_send(event, "msg_kick_perm_bot", {}, f"移除失败：{exc.code} {exc.message}")
            else:
                _m = await self._report_send(event, "msg_kick_fail", {"错误信息": f"{exc.code} {exc.message}", "error": f"{exc.code} {exc.message}"}, f"移除失败：{exc.code} {exc.message}")
            if _m: yield _m
    async def _impl_cmd_auto_approval(self, event: AstrMessageEvent, action: str = "列表", *raw_args):
        """中文说明：命令：配置入群自动审批规则。"""
        args = [str(x) for x in raw_args if str(x or "").strip()]
        if not self._is_admin(event):
            _m = await self._report_send(event, "msg_not_admin", {}, "仅管理员可以操作自动审批策略。")
            if _m: yield _m
            return
        client = self._qq_client_for_event(event)
        if client is None:
            yield event.plain_result("无法获取 QQ 官机凭据，请检查 AstrBot 平台配置。"); return
        try:
            if action == "列表":
                data = await client.list_join_approval_strategies()
                rows = data.get("strategies") or data.get("list") or []
                if not rows:
                    yield event.plain_result("当前没有 QQ 官方自动审批策略。"); return
                lines = ["QQ 官方自动审批策略："]
                for row in rows[:20]:
                    lines.append(f"{row.get('strategy_id', '')} | enable={row.get('is_enable')} | {row.get('remark', '')}")
                yield event.plain_result("\n".join(lines)); return
            if action == "执行":
                if not args:
                    yield event.plain_result("用法：/群管 自动审批 执行 <策略ID>"); return
                await client.execute_join_approval_strategy(args[0])
                if self.store: self.store.audit("INFO", "auto_approval", f"execute strategy_tail={args[0][-6:]}")
                yield event.plain_result("已触发策略执行（异步扫描，约 10 分钟）。"); return
            if action in {"创建", "修改", "删除", "白名单", "启用", "停用"}:
                if action == "创建":
                    body = json.loads(" ".join(args))
                    if not isinstance(body, dict): raise ValueError("body must be object")
                    await client.create_join_approval_strategy(body)
                elif action == "修改":
                    if len(args) < 2: raise ValueError("需要 strategy_id + JSON")
                    body = json.loads(" ".join(args[1:]))
                    if not isinstance(body, dict): raise ValueError("body must be object")
                    await client.update_join_approval_strategy(args[0], body)
                elif action == "删除":
                    if not args: raise ValueError("需要 strategy_id")
                    await client.delete_join_approval_strategy(args[0])
                elif action == "白名单":
                    if len(args) < 2: raise ValueError("需要 strategy_id + JSON")
                    body = json.loads(" ".join(args[1:]))
                    if not isinstance(body, dict): raise ValueError("body must be object")
                    await client.update_join_approval_whitelist(args[0], body)
                else:
                    if not args: raise ValueError("需要 strategy_id")
                    await client.update_join_approval_strategy(args[0], {"is_enable": "on" if action == "启用" else "off"})
                if self.store: self.store.audit("INFO", "auto_approval", f"{action} ok")
                yield event.plain_result(f"自动审批操作完成：{action}"); return
            yield event.plain_result("用法：/群管 自动审批 列表|执行 <id>|创建 <JSON>|修改 <id> <JSON>|删除 <id>|启用/停用 <id>|白名单 <id> <JSON>")
        except QQAPIError as exc:
            self._log_event_error(event, "qq_api", exc, op="cmd_auto_approval")
            yield event.plain_result(f"自动审批操作失败：{exc.code} {exc.message}")
        except Exception as exc:
            yield event.plain_result(f"自动审批参数错误：{type(exc).__name__} {str(exc)[:80]}")
    async def _impl_cmd_members(self, event: AstrMessageEvent, action: str = "列表", *raw_args):
        """中文说明：命令：查询成员档案与进退群统计。"""
        args = [str(x) for x in raw_args if str(x or "").strip()]
        if not self._is_admin(event):
            _m = await self._report_send(event, "msg_not_admin", {}, "仅管理员可以管理成员档案。")
            if _m: yield _m
            return
        if getattr(self, "members", None) is None and self.store is not None:
            try:
                self.members = MemberService(self.store)
            except Exception:
                pass
        if getattr(self, "members", None) is None or self.store is None:
            yield event.plain_result("SQLite 不可用，当前为维护模式。")
            return
        gid = self._event_gid(event)
        if action in {"查", "改名", "设置", "备注", "删除", "删", "退群"}:
            if not args and not self._extract_mentions(event):
                yield event.plain_result("请指定成员：@成员 / 昵称 / openid"); return
            _oid, _merr = self._resolve_member(event, gid, args[0] if args else "")
            if not _oid:
                yield event.plain_result(_merr or "未找到成员。"); return
            if args:
                args[0] = _oid
            else:
                args = [_oid]
        elif action in {"拉取", "同步"} and args and args[0] not in {"全部", "all"}:
            _oid, _merr = self._resolve_member(event, gid, args[0])
            if not _oid:
                yield event.plain_result(_merr or "未找到成员。"); return
            args[0] = _oid
        if action == "列表":
            status = ""
            if args and args[0] in {"在群", "active"}:
                status = "active"; args = args[1:]
            elif args and args[0] in {"已退", "退群", "left"}:
                status = "left"; args = args[1:]
            rows = self.members.list(gid, " ".join(args), limit=20, status=status) if status else self.members.list(gid, " ".join(args), limit=20)
            if not rows:
                yield event.plain_result("当前没有成员档案。"); return
            lines = ["成员档案（前 20 条）："]
            for r in rows:
                lines.append(f"{r['openid']} | {r['username'] or '-'} | 群昵称:{r['group_nickname'] or '-'} | 备注:{r['note'] or '-'} | {r['status']}")
            yield event.plain_result("\n".join(lines))
        elif action == "查" and args:
            r = self.store.get_member(gid, args[0])
            if not r:
                yield event.plain_result("未找到成员。")
            else:
                yield event.plain_result(f"openid={r['openid']}\n用户昵称={r['username'] or '-'}\n群昵称={r['group_nickname'] or '-'}\n备注={r['note'] or '-'}\n状态={r['status']}\n入群次数={r.get('join_count',0)}｜退群次数={r.get('leave_count',0)}")
        elif action in {"改名", "设置"} and len(args) >= 2:
            ok = self.store.update_member_fields(gid, args[0], username=" ".join(args[1:])[:80])
            yield event.plain_result(f"已更新昵称：{args[0]}" if ok else "成员不存在或昵称为空。")
        elif action == "备注" and args:
            note = " ".join(args[1:])[:300] if len(args) >= 2 else ""
            ok = self.store.update_member_fields(gid, args[0], note=note)
            yield event.plain_result(f"备注已更新：{args[0]} → {note or '（空）'}" if ok else "成员不存在。")
        elif action in {"删除", "删"} and args:
            ok = self.store.delete_member(gid, args[0])
            yield event.plain_result(f"已从档案删除：{args[0]}" if ok else "成员不存在。")
        elif action == "退群" and args:
            ok = self.members.mark_left(gid, args[0])
            yield event.plain_result("已标记退群并累计退群次数。" if ok else "成员不存在或已退群。")
        elif action == "清理":
            n = self.store.clear_left_members(gid)
            yield event.plain_result(f"已清理退群成员：{n}")
        elif action in {"拉取", "同步"}:
            client = self._qq_client_for_event(event)
            if client is None:
                yield event.plain_result("无法获取 QQ 官机凭据。"); return
            rows = args or [None]
            # single member refresh when openid passed, otherwise group member sync
            if args and args[0] not in {"全部", "all"}:
                try:
                    data = await client.get_group_member(gid, args[0])
                    ok = self.store.update_member_fields(gid, args[0], username=str(data.get("username") or data.get("nickname") or ""),
                                                         group_nickname=str(data.get("nickname") or data.get("member_nickname") or ""))
                    yield event.plain_result("已刷新成员资料。" if ok else "官方接口未返回昵称。")
                except QQAPIError as exc:
                    self._log_event_error(event, "qq_api", exc, op="cmd_members")
                    yield event.plain_result(f"拉取失败：{exc.code} {exc.message}"); return
                return
            try:
                members = await client.list_group_members(gid)
            except QQAPIError as exc:
                self._log_event_error(event, "qq_api", exc, op="cmd_members")
                yield event.plain_result(f"拉取失败：{exc.code} {exc.message}"); return
            n = 0
            for m in members or []:
                uid = str(m.get("member_openid") or m.get("openid") or "")
                if not uid: continue
                if self.store.update_member_fields(gid, uid, username=str(m.get("username") or ""),
                                                   group_nickname=str(m.get("nickname") or m.get("member_nickname") or "")):
                    n += 1
            yield event.plain_result(f"已从官方接口同步 {n} 名成员资料。")
        else:
            yield event.plain_result(
                "用法：/群管 成员 列表 [关键词|在群|已退]\n"
                "/群管 成员 查 <openid>\n"
                "/群管 成员 改名 <openid> <昵称>\n"
                "/群管 成员 备注 <openid> <备注>\n"
                "/群管 成员 删除 <openid>\n"
                "/群管 成员 退群 <openid>｜清理｜拉取 [openid]"
            )
    async def _impl_cmd_lexicon(self, event: AstrMessageEvent, action: str='列表', *raw_args):
        """中文说明：命令：查询/管理词库词条。"""
        args = [str(x) for x in raw_args if str(x or "").strip()]
        if self.lexicons is None or self.store is None:
            yield event.plain_result('SQLite 不可用，当前为维护模式。')
            return
        else:
            gid = self._event_gid(event)
            if action == '列表':
                rows = self.lexicons.list()
                if not rows:
                    yield event.plain_result('当前没有词库。')
                else:
                    yield event.plain_result('\n'.join((f"{r['id']}. {r['name']} [{r['kind']}] enabled={r['enabled']} words={len((r.get('data') or {}).get('words') or [])}" for r in rows)))
            else:
                if action == '详情' and args:
                    row = self.store.get_lexicon(args[0])
                    if not row:
                        yield event.plain_result('词库不存在。')
                        return
                    else:
                        data = row.get('data') or {}
                        words = data.get('words') or []
                        patterns = data.get('patterns') or []
                        body = '、'.join(map(str, words[:80]))
                        if patterns:
                            body += ('\n' if body else '') + '正则：' + '、'.join(map(str, patterns[:40]))
                        yield event.plain_result(f"{row['name']}（{len(words)} 词 + {len(patterns)} 条正则，enabled={row['enabled']}）\n" + body)
                else:
                    if action == '导出' and args:
                        row = self.store.get_lexicon(args[0])
                        if not row:
                            yield event.plain_result('词库不存在。')
                        else:
                            data = row.get('data') or {}
                            words = data.get('words') or []
                            patterns = data.get('patterns') or []
                            lines = [str(x) for x in words[:200]] + ['re:' + str(x) for x in patterns[:100]]
                            yield event.plain_result(f"词库 {row['name']}（{len(words)} 词 + {len(patterns)} 条正则）：\n" + '\n'.join(lines))
                    else:
                        if action in {'停用', '启用'} and args:
                            if not self._is_admin(event):
                                yield event.plain_result('仅管理员可以修改词库。')
                            else:
                                ok = self.store.set_lexicon_enabled(args[0], action == '启用')
                                yield event.plain_result(('已启用：' if action == '启用' else '已停用：') + args[0] if ok else '词库不存在。')
                        else:
                            if action == '重命名' and len(args) >= 2:
                                if not self._is_admin(event):
                                    yield event.plain_result('仅管理员可以修改词库。')
                                else:
                                    ok = self.store.rename_lexicon(args[0], args[1])
                                    yield event.plain_result(f'已重命名：{args[0]} → {args[1]}' if ok else '重命名失败（词库不存在或新名称冲突）。')
                            else:
                                if action == '应用' and args:
                                    if not self._is_admin(event):
                                        yield event.plain_result('仅管理员可以修改词库。')
                                        return
                                    else:
                                        row = self.store.get_lexicon(args[0])
                                        if not row:
                                            yield event.plain_result('词库不存在。')
                                            return
                                        else:
                                            cfg = self.store.all_group_settings(gid)
                                            names = list(cfg.get('enabled_lexicons') or [])
                                            if row['name'] not in names:
                                                names.append(row['name'])
                                            self.store.set_group_setting(gid, 'enabled_lexicons', names)
                                            yield event.plain_result('已应用到本群：' + row['name'])
                                else:
                                    if action == '测试' and args:
                                        text = ' '.join(args)
                                        if self.pipeline is None or self.moderation is None:
                                            yield event.plain_result('审核引擎不可用。')
                                            return
                                        else:
                                            kws = self.lexicons.keywords_for_group(gid)
                                            pats = self.lexicons.patterns_for_group(gid)
                                            res = self.moderation.evaluate(gid, text, kws, patterns=pats, enable_keyword=True, enable_model=False)
                                            yield event.plain_result(f"词库测试：{res.get('result')}｜来源：{res.get('source')}｜命中：{','.join(res.get('matched') or []) or '-'}")
                                    else:
                                        if action == '删除' and args:
                                            if not self._is_admin(event):
                                                yield event.plain_result('仅管理员可以修改词库。')
                                            else:
                                                yield event.plain_result('已删除词库。' if self.lexicons.delete(args[0]) else '词库不存在。')
                                        else:
                                            if action == '添加' and len(args) >= 2:
                                                if not self._is_admin(event):
                                                    yield event.plain_result('仅管理员可以修改词库。')
                                                else:
                                                    words = str(args[1]).replace('，', ',').replace('\n', ',').split(',')
                                                    row = self.lexicons.upsert_keywords(args[0], words)
                                                    yield event.plain_result(f"已保存词库：{row['name']}（{len(words)} 词）")
                                            else:
                                                yield event.plain_result('用法：/群管 词库 列表｜添加 <名称> <词1,词2>｜删除 <名称>\n/群管 词库 详情|导出 <名称>｜启用|停用 <名称>｜重命名 <旧> <新>｜应用 <名称>｜测试 <文本>')
    async def _impl_cmd_rules(self, event: AstrMessageEvent, action: str = "列表", *raw_args):
        """中文说明：命令：查看或修改本群群规。"""
        args = [str(x) for x in raw_args if str(x or "").strip()]
        if self.rules is None:
            yield event.plain_result("SQLite 不可用，当前为维护模式。"); return
        gid = self._event_gid(event)
        if action == "列表":
            rows = self.rules.list(gid, enabled_only=False)
            if not rows:
                _m = await self._report_send(event, "mod_rules_empty", {"group": gid}, "当前群没有群规。")
                if _m: yield _m
                return
            yield event.plain_result("\n".join(f"{r['id']}. [{'on' if r.get('enabled',1) else 'off'}|{r['severity']}] {r['content']}" for r in rows))
        elif action == "模板":
            if not args:
                yield event.plain_result(rule_templates.render_list()); return
            name = args[0]
            tpl = rule_templates.TEMPLATES.get(name)
            if not tpl:
                yield event.plain_result(f"没有模板「{name}」。可用：{' / '.join(rule_templates.TEMPLATES)}"); return
            if len(args) >= 2 and args[1] in {"应用", "apply"}:
                if not self._is_admin(event):
                    _m = await self._report_send(event, "mod_need_admin", {}, "仅管理员可以修改群规。")
                    if _m: yield _m
                    return
                existing = {str(r.get("content") or "") for r in self.rules.list(gid, enabled_only=False)}
                added = 0
                for r in rule_templates.rules_for(name):
                    if r["content"] in existing: continue
                    self.rules.add(gid, r["content"], r["severity"], r["mute_minutes"]); added += 1
                yield event.plain_result(f"模板「{name}」已应用：新增 {added} 条，当前共 {len(self.rules.list(gid, enabled_only=False))} 条。")
            else:
                yield event.plain_result(rule_templates.render_preview(name, len(self.rules.list(gid, enabled_only=False))))
        elif action == "添加" and args:
            if not self._is_admin(event):
                _m = await self._report_send(event, "mod_need_admin", {}, "仅管理员可以修改群规。")
                if _m: yield _m
                return
            from ...core.common import parse_rule_add
            parsed = parse_rule_add(" ".join(args))
            if not parsed:
                yield event.plain_result("群规格式无效。用法：/群管 群规 添加 名称 | 说明 | 时长（如 10分钟/1小时，省略默认 1 小时）"); return
            _content, _sev, _mins, _name, _desc = parsed
            rid = self.rules.add(gid, _content, _sev, _mins)
            _sev_cn = {"low": "低", "normal": "普通", "high": "高"}.get(_sev, _sev)
            _dur_cn = f"{_mins} 分钟" if _mins < 60 or _mins % 60 else f"{_mins // 60} 小时"
            yield event.plain_result(f"已添加规则 #{rid}：{_content}（严重度：{_sev_cn}，禁言 {_dur_cn}）")
        elif action == "设置" and len(args) >= 2:
            if not self._is_admin(event):
                _m = await self._report_send(event, "mod_need_admin", {}, "仅管理员可以修改群规。")
                if _m: yield _m
                return
            try: rid = int(args[0])
            except ValueError:
                yield event.plain_result("用法：/群管 群规 设置 <id> <新内容>"); return
            ok = self.rules.update(gid, rid, content=" ".join(args[1:]))
            yield event.plain_result("已更新。" if ok else "规则不存在。")
        elif action in {"启用", "停用"} and args:
            if not self._is_admin(event):
                _m = await self._report_send(event, "mod_need_admin", {}, "仅管理员可以修改群规。")
                if _m: yield _m
                return
            try: rid = int(args[0])
            except ValueError:
                yield event.plain_result("用法：/群管 群规 启用|停用 <id>"); return
            ok = self.rules.update(gid, rid, enabled=(action == "启用"))
            yield event.plain_result(("已启用。" if action == "启用" else "已停用。") if ok else "规则不存在。")
        elif action == "删除" and args:
            if not self._is_admin(event):
                _m = await self._report_send(event, "mod_need_admin", {}, "仅管理员可以修改群规。")
                if _m: yield _m
                return
            try: ok = self.rules.delete(gid, int(args[0]))
            except ValueError: ok = False
            yield event.plain_result("已删除。" if ok else "规则不存在或参数无效。")
        elif action == "清空":
            if not self._is_admin(event):
                _m = await self._report_send(event, "mod_need_admin", {}, "仅管理员可以修改群规。")
                if _m: yield _m
                return
            yield event.plain_result(f"已清空：{self.rules.clear(gid)} 条。")
        else:
            yield event.plain_result("用法：/群管 群规 列表|模板 [名称] [应用]|添加 <文本>|设置 <id> <内容>|启用|停用 <id>|删除 <id>|清空")
    async def _impl_cmd_revoke_penalty(self, event: AstrMessageEvent, *raw_args):
        """中文说明：命令：撤销一条已生效的处罚记录（可逆动作）。"""
        tokens = [str(x).strip() for x in raw_args if str(x or "").strip()]
        reason_tokens: list[str] = []
        if not self._is_admin(event):
            yield event.plain_result("仅管理员可以撤销处罚。"); return
        if self.store is None or self.penalties is None:
            yield event.plain_result("SQLite 不可用，当前为维护模式。"); return
        gid = self._event_gid(event)
        mentions = self._extract_mentions(event)
        pid: int | None = None
        target = ""; target_token_idx = -1
        # 1) explicit penalty id (must be an existing penalty in this group)
        for i, tok in enumerate(tokens):
            if re.fullmatch(r"\d{1,10}", tok):
                row = self.store.get_penalty(int(tok))
                if row and row.get("group_id") == gid:
                    pid = int(tok)
                    reason_tokens = [x for j, x in enumerate(tokens) if j != i]
                    break
        # 2) resolve target member from @component or token (@name / nickname / openid)
        if pid is None:
            if mentions:
                target = str(mentions[0]["id"])
            for i, tok in enumerate(tokens):
                if i == target_token_idx:
                    continue
                cleaned = self._clean_mention_markup(tok)
                if mentions and (cleaned == mentions[0]["id"] or (mentions[0].get("name") and tok.lstrip("@") == mentions[0]["name"])):
                    target = target or str(mentions[0]["id"]); continue
                oid, _err = self._resolve_member(event, gid, tok)
                if oid:
                    target = target or oid
                    continue
                # non-member token becomes reason text
                reason_tokens.append(tok)
            if target and pid is None:
                active = [p for p in self.store.list_penalties(gid, "active")
                          if str(p.get("user_id") or "") == target and str(p.get("action_type") or "") == "mute"]
                if active:
                    active.sort(key=lambda x: int(x.get("id") or 0), reverse=True)
                    pid = int(active[0]["id"])
                else:
                    any_active = [p for p in self.store.list_penalties(gid, "active") if str(p.get("user_id") or "") == target]
                    if any_active:
                        yield event.plain_result("该成员当前只有不可逆处罚（撤回/踢人），没有可撤销的禁言处罚。"); return
                    yield event.plain_result("该成员没有生效中的禁言处罚。"); return
        if pid is None:
            yield event.plain_result("用法：/群管 撤销 <处罚ID|@成员> [原因]；也可直接 @成员 撤销其最近一次生效禁言。"); return
        row = self.store.get_penalty(pid)
        if not row or row["group_id"] != gid:
            yield event.plain_result("处罚记录不存在或不属于当前群。"); return
        if row["status"] != "active":
            yield event.plain_result("该处罚已经处理过。"); return
        if row["action_type"] != "mute":
            yield event.plain_result("只有禁言记录支持自动撤销；撤回/踢人不可逆。"); return
        # clean mention markup out of reason
        reason = [self._clean_mention_markup(x) for x in reason_tokens if not self._clean_mention_markup(x).startswith("<@") ]
        reason = [x for x in reason if x and x not in {"<@!"}]
        client = self._qq_client_for_event(event)
        if client is None:
            yield event.plain_result("无法获取 QQ 官机凭据。"); return
        try:
            await client.restrict_chat_setting(gid, row["user_id"], op="del")
            ok = self.penalties.mark_revoked(pid, str(event.get_sender_id() or ""), " ".join(reason))
            if self.store: self.store.audit("INFO", "penalty", f"revoke id={pid} ok={ok}")
            _vars = {"_uid": row.get("user_id") or "", "判定编号": row.get("verdict_id") or pid, "成员": str((self.store.get_member(gid, str(row.get("user_id") or "")) or {}).get("username") or row.get("user_id") or ""), "user": str((self.store.get_member(gid, str(row.get("user_id") or "")) or {}).get("username") or row.get("user_id") or ""),
                     "处罚内容": f"{row.get('action_type')} #{pid}", "解除禁言": "已解除" if ok else "未确认",
                     "操作人": str(event.get_sender_id() or ""), "原因行": ("\n- 原因：" + " ".join(reason)) if reason else ""}
            _m = await self._report_send(event, "msg_mod_revoke", _vars, "已解除禁言并撤销处罚记录。" if ok else "QQ 操作成功，但记录状态未更新。")
            if _m: yield _m
        except QQAPIError as exc:
            self._log_event_error(event, "qq_api", exc, op="cmd_revoke_penalty")
            yield event.plain_result(f"撤销失败：{exc.code} {exc.message}")
    async def _impl_cmd_backup(self, event: AstrMessageEvent, action: str='创建', *raw_args):
        """中文说明：命令：创建/查看/恢复数据备份。"""
        name = " ".join(str(x) for x in raw_args if str(x or "").strip())
        if not self._is_admin(event):
            yield event.plain_result('仅管理员可以备份/恢复。')
            return
        else:
            if self.store is None:
                yield event.plain_result('SQLite 不可用，当前为维护模式。')
            else:
                bdir = Path(self.data_dir) / 'backups'
                try:
                    if action == '创建':
                        info = backup_sqlite(self.store, bdir, kind='manual', reason='manual')
                        self.store.audit('INFO', 'backup', f"manual {info['name']}")
                        yield event.plain_result(f"已备份：{info['name']} ({info['size']} bytes)")
                    else:
                        if action == '列表':
                            rows = list_backups(bdir)
                            yield event.plain_result('备份列表：\n' + '\n'.join((f"{r['name']}｜{r.get('kind_label') or '历史备份'}｜{r['size']} bytes" for r in rows)) if rows else '没有备份。')
                        else:
                            if action == '恢复' and name:
                                res = restore_sqlite(self.store, bdir, name)
                                self.store.audit('INFO', 'backup', f"restore {name} safety={res['safety_backup']['name']}")
                                yield event.plain_result(f"已恢复 {name}；恢复前安全备份：{res['safety_backup']['name']}")
                            else:
                                yield event.plain_result('用法：/群管 备份 创建|列表|恢复 <backup-name>')
                except Exception as exc:
                    yield event.plain_result(f'备份操作失败：{type(exc).__name__}: {str(exc)[:80]}')
    async def _impl_cmd_template_send(self, event: AstrMessageEvent, key: str = ""):
        """中文说明：命令：向当前群测试发送指定模板。"""
        if not self._is_admin(event):
            yield event.plain_result("仅管理员可以发送模板测试。"); return
        if not key:
            yield event.plain_result("用法：/群管 模板发送 <key>"); return
        try:
            used = await self.send_template(event, key, {"user": event.get_sender_name(), "group": self._event_gid(event)})
            if self.store: self.store.audit("INFO", "templates", f"send {key} format={used}")
        except Exception as exc:
            yield event.plain_result(f"模板发送失败：{type(exc).__name__}")
    async def _impl_cmd_group_info(self, event: AstrMessageEvent):
        """中文说明：命令：查看当前群配置与统计摘要。"""
        if not self._is_admin(event):
            yield event.plain_result('仅管理员可以查看群信息。')
            return
        else:
            client = self._qq_client_for_event(event)
            if client is None:
                yield event.plain_result('无法获取 QQ 官机凭据。')
                return
            else:
                gid = self._event_gid(event)
                try:
                    data = await client.get_group_info(gid)
                    yield event.plain_result(f"群名：{data.get('group_name', '')}\n群主：{data.get('group_owner_openid', '')}\n人数：{data.get('member_count', '')}")
                except QQAPIError as exc:
                    self._log_event_error(event, 'qq_api', exc, op='cmd_group_info')
                    yield event.plain_result(f'查询失败：{exc.code} {exc.message}（可能需要平台白名单 11253）')
    async def _impl_cmd_audit(self, event: AstrMessageEvent, *raw_args):
        """中文说明：命令：查看或切换本群审核开关/测试状态。"""
        _all = [str(x) for x in raw_args if str(x or "").strip()]
        a = _all[0] if _all else ""; b = _all[1] if len(_all) > 1 else ""; rest = _all[1:]
        if not self._is_admin(event):
            yield event.plain_result("仅管理员可以操作审核功能。"); return
        if self.store is None or self.pipeline is None:
            yield event.plain_result("SQLite 不可用，当前为维护模式。"); return
        gid = self._event_gid(event)
        sub = str(a or "").strip()
        if sub == "试跑":
            val = str(b or "").strip().lower()
            if val in {"开", "on", "true", "1"}:
                self.store.set_group_setting(gid, "dry_run", True)
                yield event.plain_result("已开启试运行：只判定不执行。")
            elif val in {"关", "off", "false", "0"}:
                self.store.set_group_setting(gid, "dry_run", False)
                yield event.plain_result("已关闭试运行：判定后将真实撤回/禁言，请确认群规已调好。")
            else:
                yield event.plain_result("用法：/群管 审核 试跑 开|关")
            return
        if sub == "自我介绍":
            ok = await self._event_send_template(gid, str(event.get_platform_id() or ""), "msg_group_intro", {"group": gid})
            yield event.plain_result("已发送本群群管介绍。" if ok else "发送失败：缺少凭据或主动消息额度不足。")
            return
        if sub in {"状态", "查看"}:
            st = self.store.all_group_settings(gid)
            ov = self.stats.group_overview(gid) if self.stats else {}
            today = self.store.count_verdicts_today(gid)
            yield event.plain_result(
                f"【本群审核状态】\n审核开关：{'开' if bool(st.get('audit_enabled', False)) else '关'}｜试运行：{'开' if bool(st.get('dry_run', True)) else '关'}\n"
                f"关键词：{'开' if bool(st.get('enable_keyword', True)) else '关'}｜模型：{'开' if bool(st.get('enable_model', False)) else '关'}｜动作：{st.get('moderation_action') or 'notice'}\n"
                f"群规：{ov.get('rules', 0)} 条｜累计判定：{ov.get('verdicts', 0)}（违规 {ov.get('violations', 0)}）｜今日：{today.get('total', 0)}（违规 {today.get('violation', 0)}）"
            ); return
        if sub == "测试":
            _text_parts = list(rest)
        else:
            _text_parts = _all
        text = " ".join(_text_parts).strip()
        if not text:
            yield event.plain_result("用法：/群管 审核 状态｜试跑 开|关｜自我介绍｜测试 <文本> [前科=3]"); return
        extra = self.lexicons.keywords_for_group(gid) if self.lexicons else []
        res = await self.pipeline.handle_text_async(gid, str(event.get_sender_id() or ""), text,
                                                   str(event.get_sender_name() or ""), extra, force=True,
                                                   use_cache=False)
        yield event.plain_result(f"审核结果：{res.get('result')} | 来源：{res.get('source')} | 命中：{','.join(res.get('matched') or []) or '-'} | 缓存：{res.get('cache_hit')}")
    async def _impl_cmd_report(self, event: AstrMessageEvent, *raw_args):
        """中文说明：命令：举报消息（支持引用、附件、语音转写等来源）。"""
        extra = " ".join(str(x) for x in raw_args if str(x or "").strip())
        if self.store is None or self.pipeline is None:
            yield event.plain_result("SQLite 不可用，当前为维护模式。"); return
        gid = self._event_gid(event)
        cfg = self.store.all_group_settings(gid)
        if not bool(cfg.get("report_enabled", True)) and not bool(cfg.get("audit_enabled", False)):
            _m = await self._report_send(event, "mod_disabled", {"group": gid}, "本群未开启举报审核。")
            if _m: yield _m
            return
        quote = extract_quote(event)
        if not quote.quoted and not extra:
            msg = await self._report_send(event, "mod_no_quote", {}, "请先引用要举报的消息，再发送 /群管 举报。")
            if msg: yield msg
            return
        if str(quote.unsupported or "") in {"video", "node"}:
            msg = await self._report_send(event, "mod_unsupported_msg_type", {},
                                          "暂不支持视频/转发消息审核，请引用文字或图片消息。")
            if msg: yield msg
            return
        target = self._resolve_quoted_target(event, quote)
        text = (str(target.get("text") or "") + ("\n" + extra if extra else "")).strip()
        images = list(target.get("images") or [])
        files = list(target.get("files") or [])
        file_names = dict(target.get("file_names") or {})
        voices = list(target.get("voices") or [])
        # Quoted file/voice-only messages: extract text via existing media pipeline
        # when the group enabled file parsing / voice transcription.
        sender = str(event.get_sender_id() or "")
        _rb0, _rg0 = self._scope_parts(gid)
        if not text and (files or voices):
            try:
                from ...adapters.astrbot.media import MediaAttachment
                from ...adapters.astrbot.events import normalize_media_url as _nurl
                atts = []
                for src in voices[:4]:
                    nu = _nurl(src); is_http = str(nu).startswith(("http://", "https://"))
                    atts.append(MediaAttachment(kind="voice", url=str(nu) if is_http else "", path="" if is_http else str(nu)))
                for src in files[:4]:
                    nu = _nurl(src); is_http = str(nu).startswith(("http://", "https://"))
                    _fname = str(file_names.get(src) or file_names.get(str(nu)) or Path(str(nu).split("?")[0]).name or "file")
                    atts.append(MediaAttachment(kind="file", url=str(nu) if is_http else "", path="" if is_http else str(nu),
                                                name=_fname))
                self._ctx_log("INFO", "media", "quote_extract_start", bot=_rb0, group=_rg0, result="start",
                              detail=f"voices={len(voices)} files={len(files)} file_text={bool(cfg.get('enable_file_text', False))} voice_text={bool(cfg.get('enable_voice_text', False))}")
                def _media_log(status, kind, detail):
                    self._ctx_log("WARN" if status in ("failed", "empty") else "INFO", "media", f"quote_{kind}", bot=_rb0, group=_rg0,
                                  result=status, detail=detail)
                gathered = await collect_media_text(
                    atts,
                    enable_file_text=bool(cfg.get("enable_file_text", False)),
                    file_max_mb=int(cfg.get("file_max_mb") or 5),
                    downloader=download_media,
                    enable_voice_text=bool(cfg.get("enable_voice_text", False)),
                    stt_fn=self._stt_transcribe,
                    voice_max_seconds=int(cfg.get("voice_max_seconds") or 60),
                    on_event=_media_log,
                )
                if str(gathered or "").strip():
                    text = (str(gathered).strip() + ("\n" + extra if extra else "")).strip()
                    self._ctx_log("INFO", "media", "quote_extract", bot=_rb0, group=_rg0, result="ok",
                                  detail=f"voices={len(voices)} files={len(files)} chars={len(text)}")
                else:
                    _why = []
                    if files and not bool(cfg.get("enable_file_text", False)): _why.append("未开启文件文本解析")
                    if voices and not bool(cfg.get("enable_voice_text", False)): _why.append("未开启语音转写")
                    if not _why: _why.append("图片/文件下载失败或语音转写无结果")
                    self._ctx_log("WARN", "media", "quote_extract", bot=_rb0, group=_rg0, result="empty",
                                  content=f"引用文件/语音未提取到文字：{'；'.join(_why)}", detail=f"voices={len(voices)} files={len(files)}")
            except Exception as exc:
                self._ctx_log("WARN", "media", "quote_extract", bot=_rb0, group=_rg0, result="failed",
                              content=f"引用文件/语音解析异常：{type(exc).__name__}: {str(exc)[:120]}",
                              detail=f"error={type(exc).__name__}: {str(exc)[:120]}")
        if not text and not images:
            _fvid = 0
            if quote.quoted and not files and not voices:
                msg = await self._report_send(event, "mod_quote_lost", {}, "没找到你引用的那条消息，请重新引用违规消息后再试。")
            else:
                _reason = "引用文件/语音未提取到文字（未开启解析、下载失败或语音转写失败）"
                try:
                    _fvid = self.store.record_verdict(
                        gid, "needs_model", user_id=str(target.get("user_id") or sender), source="report:media",
                        matched=[], reason=_reason, action="failed", content_text="[文件/语音]",
                        msg_id=str(target.get("message_id") or ""), reporter=sender,
                        target_name=str(target.get("username") or ""))
                except Exception:
                    pass
                msg = await self._report_send(event, "mod_unsupported_msg_type", {},
                                              f"引用消息只有文件/语音，但未能提取到文字（已记录 #{_fvid or '-'}；请检查文件解析/语音转写开关或模型配置）。")
            if msg: yield msg
            return
        ok, _why = self._report_limit_ok(gid, sender, cfg)
        if not ok:
            msg = await self._report_send(event, "mod_report_limit", {}, "举报过于频繁，请稍后再试。")
            if msg: yield msg
            return
        uid = str(target.get("user_id") or "")
        if not uid and quote.quoted:
            _ub, _ug = self._scope_parts(gid)
            self._ctx_log("WARN", "report", "target_unknown", bot=_ub, group=_ug, result="unknown",
                          content="引用消息未能识别发送者 openid：将保持成员为空，不会把举报人误记为被举报成员",
                          detail=f"reporter={sender[-6:]} images={len(images)} files={len(files)} voices={len(voices)}")
        _usrc = str(target.get("source") or "")
        if uid and uid == sender and _usrc in ("cache", "media_cache", "db_cache", "kind_cache"):
            yield event.plain_result("不能举报自己。"); return
        if uid and uid == sender:
            # raw_author 等弱来源不可信，视为未知目标，避免把小号举报大号误判成自己
            uid = ""; target["user_id"] = ""; _usrc = "quote"
        mid = str(target.get("message_id") or "")
        if mid.startswith(("REFIDX", "TMP_")):
            mid = ""
        if mid:
            existing = self.store.find_verdict_by_msg(gid, mid)
            if existing:
                _act_raw = str(existing.get("action") or "")
                _pending_review = (_act_raw in ("pending", "pending_review") and not int(existing.get("executed") or 0) and not int(existing.get("dry_run") or 0))
                _member = str(existing.get("target_name") or existing.get("user_id") or "")
                _res_map = {"violation": "违规", "normal": "正常（未违规）", "needs_model": "待人工复核", "failed": "审核失败"}
                _act_map = {"pending": "待人工复核", "pending_review": "待人工复核", "dismissed": "已忽略", "mute": "已禁言",
                            "recall": "已撤回", "recall_mute": "已撤回并禁言", "notice": "仅提醒", "none": "未处罚",
                            "dry_run": "试运行（未执行）", "failed": "处理失败"}
                if _pending_review:
                    _fb = f"这条消息已经在人工复核队列里啦（记录 #{existing['id']}），无需重复举报～ 管理员复核后会给出结果。"
                    _msg = await self._report_send(event, "msg_report_pending_review",
                        {"记录ID": str(existing["id"]), "成员": _member, "原因": str(existing.get("reason") or "")}, _fb)
                else:
                    _fb = f"这条消息此前已经处理过啦（记录 #{existing['id']}，结果：{_res_map.get(str(existing.get('result') or ''), existing.get('result') or '已判定')}，处理：{_act_map.get(_act_raw, _act_raw or '已处理')}），不会重复判定～"
                    _msg = await self._report_send(event, "msg_report_already_handled",
                        {"记录ID": str(existing["id"]), "成员": _member,
                         "结果": _res_map.get(str(existing.get("result") or ""), str(existing.get("result") or "已判定")),
                         "动作": _act_map.get(_act_raw, _act_raw or "已处理")}, _fb)
                if _msg: yield _msg
                else: yield event.plain_result(_fb)
                return
            for item in self.store.list_penalties(gid):
                if str(item.get("target_id") or "") == mid:
                    _fb = f"这条消息此前已经处理过啦（处罚 #{item['id']}），不会重复判定～"
                    _msg = await self._report_send(event, "msg_report_already_handled",
                        {"记录ID": str(item["id"]), "成员": str(item.get("target_name") or ""),
                         "结果": "已处罚", "动作": str(item.get("action_type") or "处罚")}, _fb)
                    if _msg: yield _msg
                    else: yield event.plain_result(_fb)
                    return
            if not hasattr(self, "_report_pending"):
                self._report_pending = set()
            if (gid, mid) in self._report_pending:
                return
            self._report_pending.add((gid, mid))
        try:
            if bool(cfg.get("report_ack_enabled", True)):
                msg = await self._report_send(event, "mod_receiving", {}, "")
                if msg: yield msg
            _rb, _rg = self._scope_parts(gid)
            self._ctx_log("INFO", "report", "received", bot=_rb, group=_rg, actor=str(target.get("username") or short_openid(uid or sender)),
                          result="received", content=f"收到举报：文字 {len(text)} 字，图片 {len(images)} 张，文件 {len(files)} 个，语音 {len(voices)} 条；视觉审核 {bool(cfg.get('enable_vision', False))}",
                          detail=f"msg_id={mid[-12:] if mid else '-'} vision={bool(cfg.get('enable_vision', False))} target_tail={(uid or '-')[-6:]} target_src={_usrc} reporter_tail={sender[-6:]}")
            extra_kw = self.lexicons.keywords_for_group(gid) if self.lexicons else []
            meta = {"msg_id": mid, "reporter": sender, "target_name": str(target.get("username") or "")}
            res = {"result": "normal", "source": "empty", "matched": [], "reason": "", "verdict_id": 0}
            if text:
                self._ctx_log("INFO", "report", "text_review_start", bot=_rb, group=_rg, result="start",
                              detail=f"chars={len(text)} model={bool(cfg.get('enable_model', False))}")
                res = await self.pipeline.handle_text_async(gid, uid, text, str(target.get("username") or ""),
                                                            extra_kw, force=True, origin="report", meta=meta)
                self._ctx_log("INFO", "report", "text_review_done", bot=_rb, group=_rg, result=str(res.get("result") or ""),
                              content=f"文字审核结果：{res.get('result')} / 来源 {res.get('source')} / 命中 {','.join(res.get('matched') or []) or '-'}",
                              detail=f"verdict_id={res.get('verdict_id')} cache={res.get('cache_hit')}")
            vision_out = None
            if images and bool(cfg.get("enable_vision", False)) and (not text or res.get("result") != "violation"):
                from ...adapters.astrbot.events import normalize_media_url as _nurl
                urls = []
                for u in images:
                    nu = _nurl(u)
                    if str(nu).startswith(("http://", "https://")) and nu not in urls: urls.append(nu)
                urls = urls[:4]
                if urls:
                    vision_out = await self._vision_review(gid, urls, cfg)
                    _b, _g = self._scope_parts(gid)
                    self._ctx_log("INFO", "vision", "review",
                                  bot=_b, group=_g, result=(vision_out or {}).get("result", "none"),
                                  content=f"举报图片视觉审核：{(vision_out or {}).get('result', '未返回结果')}" + (f"（{(vision_out or {}).get('reason', '')[:80]}）" if (vision_out or {}).get("reason") else ""),
                                  detail=f"source=report images={len(urls)}")
                    if vision_out is None and not text:
                        res = {"result": "needs_model", "source": "vision", "matched": [],
                               "reason": "视觉审核未返回结果（模型不可用、超时或图片链接无效）", "verdict_id": 0}
                else:
                    self._ctx_log("WARN", "report", "vision_skipped", bot=_rb, group=_rg, result="no_url",
                                  content=f"引用消息有 {len(images)} 张图片，但没有可公网访问的图片 URL，无法视觉审核",
                                  detail=f"images={len(images)} sample={str([str(x)[:80] for x in images[:2]])}")
                    if not text:
                        res = {"result": "needs_model", "source": "vision", "matched": [],
                               "reason": "引用图片缺少可访问 URL，无法进行视觉审核", "verdict_id": 0}
            if (not text) and not images:
                res = {"result": "normal", "source": "empty", "matched": [], "reason": "", "verdict_id": 0}
            elif (not text) and not bool(cfg.get("enable_vision", False)):
                msg = await self._report_send(event, "mod_quote_image_lost", {}, "引用的是图片消息，请开启图片审核/视觉后再举报。")
                if msg: yield msg
                return
            if vision_out and vision_out.get("result") == "violation" and res.get("result") != "violation":
                vid = self.store.record_verdict(
                    gid, "violation", user_id=uid, source="report:vision", matched=[],
                    reason=str(vision_out.get("reason") or ""), action="dry_run" if cfg.get("dry_run", True) else "pending",
                    content_text=text or "[图片]", dry_run=1 if cfg.get("dry_run", True) else 0,
                    msg_id=mid, reporter=sender, target_name=str(target.get("username") or ""),
                    confidence=float(vision_out.get("confidence") or 0),
                    severity=str(vision_out.get("severity") or ""),
                    category_code=str(vision_out.get("category") or ""),
                    category_public=str(vision_out.get("category") or ""),
                    prompt_tokens=int(vision_out.get("prompt_tokens") or 0),
                    completion_tokens=int(vision_out.get("completion_tokens") or 0),
                    total_tokens=int(vision_out.get("total_tokens") or 0),
                    cached_tokens=int(vision_out.get("cached_tokens") or 0))
                res = {"result": "violation", "source": "vision", "matched": [],
                       "reason": str(vision_out.get("reason") or ""), "cache_hit": False, "verdict_id": vid,
                       "confidence": float(vision_out.get("confidence") or 0),
                       "severity": str(vision_out.get("severity") or ""),
                       "category_code": str(vision_out.get("category") or ""),
                       "category_label": str(vision_out.get("category") or ""),
                       "prompt_tokens": int(vision_out.get("prompt_tokens") or 0),
                       "completion_tokens": int(vision_out.get("completion_tokens") or 0),
                       "total_tokens": int(vision_out.get("total_tokens") or 0),
                       "cached_tokens": int(vision_out.get("cached_tokens") or 0)}
            elif vision_out and vision_out.get("result") == "normal" and not text:
                res = {"result": "normal", "source": "vision", "matched": [],
                       "reason": str(vision_out.get("reason") or "视觉模型判定未发现违规"),
                       "cache_hit": False,
                       "confidence": float(vision_out.get("confidence") or 0),
                       "severity": str(vision_out.get("severity") or ""),
                       "category_code": str(vision_out.get("category") or ""),
                       "category_label": str(vision_out.get("category") or ""),
                       "prompt_tokens": int(vision_out.get("prompt_tokens") or 0),
                       "completion_tokens": int(vision_out.get("completion_tokens") or 0),
                       "total_tokens": int(vision_out.get("total_tokens") or 0),
                       "cached_tokens": int(vision_out.get("cached_tokens") or 0)}
            vid = int(res.get("verdict_id") or 0)
            result = str(res.get("result") or "")
            matched = list(res.get("matched") or [])
            reason = str(res.get("reason") or "")
            # 举报无论正常、失败、超时都落一条判定记录，保证「记录与申诉」可查，不再出现举报后无记录
            if vid == 0 and result in ("normal", "needs_model") and (text or images):
                try:
                    _src = f"report:{res.get('source') or 'report'}"
                    vid = self.store.record_verdict(
                        gid, result, user_id=uid, source=_src, matched=matched, reason=reason,
                        action=("none" if result == "normal" else "failed"),
                        content_text=text or "[图片]", msg_id=mid, reporter=sender,
                        target_name=str(target.get("username") or ""),
                        confidence=float(res.get("confidence") or 0),
                        severity=str(res.get("severity") or ""),
                        category_code=str(res.get("category_code") or ""),
                        category_public=str(res.get("category_public") or ""),
                        prompt_tokens=int(res.get("prompt_tokens") or 0),
                        completion_tokens=int(res.get("completion_tokens") or 0),
                        total_tokens=int(res.get("total_tokens") or 0),
                        cached_tokens=int(res.get("cached_tokens") or 0))
                    res["verdict_id"] = vid
                except Exception as exc:
                    self._ctx_log("WARN", "report", "record_failed", bot=_rb, group=_rg, result="failed",
                                  detail=f"error={type(exc).__name__}: {str(exc)[:120]}")
            # 举报带图片时始终保存证据（不受历史 evidence_enabled=false 配置影响）；该开关只控制自动审核证据
            if images and result in ("violation", "normal", "needs_model"):
                try:
                    _saved_n = await self._save_report_evidence(gid, images, vid)
                    if _saved_n:
                        self._ctx_log("INFO", "evidence", "report_save", bot=_rb, group=_rg, result="ok",
                                      content=f"举报图片证据已保存 {_saved_n} 张（判定 #{vid or '-'}，结果 {result}）")
                except Exception as exc:
                    self._ctx_log("WARN", "evidence", "report_save", bot=_rb, group=_rg, result="failed",
                                  content=f"举报图片证据保存失败：{type(exc).__name__}: {str(exc)[:120]}")

            code = str(res.get("category_code") or "")
            cat_pub = str(res.get("category_public") or (categories.public_text(code) if code else ""))
            cat_label = str(res.get("category_label") or (categories.label(code) if code else ""))
            if not cat_pub:
                cat_pub = "图片审核命中" if str(res.get("source") or "") == "vision" else "违规内容"
            if not cat_label:
                cat_label = "图片审核命中" if str(res.get("source") or "") == "vision" else "违规"
            sev_label = str(res.get("severity_label") or ("违规" if result == "violation" else ""))
            basis = ("命中关键词：" + ",".join(matched[:2])) if matched else (
                "图片审核" if str(res.get("source") or "") == "vision" else ("模型语义判定" + (f"（{cat_label}）" if code else "")))
            variables = {"_uid": uid, "user": str(target.get("username") or uid or sender), "group": gid,
                         "rule": ",".join(matched[:3]) or reason, "duration": f"{int(cfg.get('mute_minutes') or 10)} 分钟",
                         "action": str(cfg.get("moderation_action") or "notice"), "reason": reason,
                         "count": 1, "error": reason or "未知错误", "verdict": "违规" if result == "violation" else "未违规",
                         "basis_detail": basis, "category": cat_pub, "category_public": cat_pub,
                         "category_label": cat_label, "category_code": code,
                         "severity_label": sev_label}
            if result == "violation":
                test_mode = bool(self._settings().get("enable_test_mode", False))
                dry = bool(cfg.get("dry_run", True)) or test_mode
                plan = self._penalty_plan(gid, uid, cfg, res)
                variables["duration"] = f"{int(plan.get('minutes') or 0)} 分钟" if plan.get("minutes") else "未禁言"
                variables["action"] = str(plan.get("action") or "none")
                variables["severity_label"] = str(plan.get("severity_effective") or variables.get("severity_label") or "违规")
                if dry:
                    tpl_key = ("mod_variant_logged" if str(res.get("source") or "") == "keyword_variant"
                               else ("mod_dry_run" if matched else "mod_dry_run_semantic"))
                    if vid:
                        self.store.update_verdict_fields(vid, action=str(plan.get("action") or "notice"), executed=0, dry_run=1,
                                                         skipped_reason="dry_run", ban_seconds=int(plan.get("seconds") or 0),
                                                         prior_offenses=int(plan.get("prior_offenses") or 0),
                                                         severity=str(plan.get("severity_effective") or ""))
                    msg = await self._report_send(event, tpl_key, variables,
                                                  f"试运行（未处罚）：{reason or '命中规则'}（计划动作：{plan.get('action')}）")
                    if msg: yield msg
                elif not uid:
                    if vid: self.store.update_verdict_fields(vid, executed=0, dry_run=0, skipped_reason="unattributed")
                    msg = await self._report_send(event, "msg_mod_unattributed",
                                                  {**variables, "verdict": "违规", "reason": "无法定位被举报消息的发送者"},
                                                  "已判定违规，但无法定位发送者，未执行处罚。")
                    if msg: yield msg
                elif bool(cfg.get("report_manual_review", False)):
                    if vid: self.store.update_verdict_fields(vid, action="pending_review", executed=0, dry_run=0, skipped_reason="manual_review")
                    msg = await self._report_send(event, "msg_mod_todo", variables, "已记入待办，等待管理员人工复核。")
                    if msg: yield msg
                    if bool(cfg.get("report_notify_admins", False)):
                        await self._notify_report_admins(gid, target, reason)
                else:
                    exec_res = await self._report_execute_action(event, gid, target, cfg, res)
                    if exec_res.get("todo"):
                        if vid:
                            self.store.update_verdict_fields(
                                vid, action="pending_review", executed=1 if exec_res.get("recall") else 0, dry_run=0,
                                skipped_reason=str(exec_res.get("reason") or "smart_todo"),
                                prior_offenses=int(exec_res.get("prior_offenses") or 0),
                                severity=str(exec_res.get("severity") or ""))
                        variables["reason"] = str(exec_res.get("reason") or "")
                        msg = await self._report_send(event, "msg_mod_todo", variables,
                                                      f"已转人工复核：{exec_res.get('reason') or '置信度不足'}")
                        if msg: yield msg
                        if bool(cfg.get("report_notify_admins", False)):
                            await self._notify_report_admins(gid, target, reason)
                    elif not exec_res.get("executed"):
                        if vid:
                            self.store.update_verdict_fields(
                                vid, action=str(exec_res.get("action") or "none"), executed=0, dry_run=0,
                                skipped_reason=str(exec_res.get("reason") or "not_executed"),
                                prior_offenses=int(exec_res.get("prior_offenses") or 0),
                                severity=str(exec_res.get("severity") or ""))
                        variables["error"] = str(exec_res.get("reason") or "执行未成功")
                        if str(exec_res.get("action")) == "none":
                            msg = await self._report_send(event, "mod_uncertain", variables,
                                                          f"置信度不足，未处罚：{variables['reason']}")
                        else:
                            msg = await self._report_send(event, "mod_failed", variables,
                                                          f"审核完成但执行失败：{variables['error']}")
                        if msg: yield msg
                        if bool(cfg.get("report_notify_admins", False)):
                            await self._notify_report_admins(gid, target, reason)
                    else:
                        if vid:
                            self.store.update_verdict_fields(
                                vid, action=str(exec_res.get("action") or "notice"),
                                executed=1, dry_run=0, ban_seconds=int(exec_res.get("seconds") or 0),
                                prior_offenses=int(exec_res.get("prior_offenses") or 0),
                                severity=str(exec_res.get("severity") or ""), skipped_reason="")
                        variables["duration"] = f"{int(exec_res.get('minutes') or 0)} 分钟" if exec_res.get("minutes") else "未禁言"
                        variables["action"] = str(exec_res.get("action") or variables.get("action"))
                        if str(res.get("source") or "") == "keyword_variant":
                            _vh = self.store.count_variant_hits(gid, uid, 7) if uid else 1
                            _vvars = {**variables, "方式": ",".join(x.replace("变体:", "") for x in matched) or "变体写法",
                                      "提醒对象": "管理员", "次数": _vh, "天数": 7,
                                      "成员": variables.get("user"), "时长": variables.get("duration")}
                            if _vh >= 3:
                                _vkey = "mod_variant_strike_muted" if exec_res.get("mute") else "mod_variant_strike_notify"
                            else:
                                _vkey = "mod_variant_recalled" if (exec_res.get("recall") or exec_res.get("mute")) else "mod_variant_logged"
                            msg = await self._report_send(event, _vkey, _vvars,
                                                          f"该消息疑似用变体写法绕过检测（{_vvars['方式']}），已记录/处理。")
                        elif exec_res.get("mute"):
                            hit_key = "mod_hit" if matched else ("mod_hit_semantic" if code else "mod_hit_general")
                            msg = await self._report_send(event, hit_key, variables,
                                                          f"已处理：{variables['user']}，{variables['duration']}，原因：{reason or '命中规则'}")
                        elif exec_res.get("warn"):
                            msg = await self._report_send(event, "msg_mod_warn", variables,
                                                          f"已警告：{variables['user']} {reason or '违反群规'}")
                        else:
                            msg = await self._report_send(event, "mod_hit", variables,
                                                          f"已处理：{variables['user']}，{reason or '命中规则'}")
                        if msg: yield msg
                        if bool(cfg.get("appeal_enabled", False)):
                            if vid:
                                # 与自动审核路径统一：发送带「审核机制复核 / @管理员复核」按钮的申诉提示
                                await self._send_appeal_prompt(event, gid, vid, variables)
                            else:
                                _ap = await self._report_send(event, "msg_appeal_prompt", variables, "如认为本次处罚有误，可提交申诉复核。")
                                if _ap: yield _ap
                        if bool(cfg.get("report_notify_admins", False)):
                            await self._notify_report_admins(gid, target, reason)
            elif result == "normal":
                if str(res.get("source") or "") == "whitelist":
                    msg = await self._report_send(event, "mod_exempt", variables, "该成员或内容在白名单中，已豁免审核。")
                    if msg: yield msg
                    return
                layer_off = (not matched and text and not bool(cfg.get("enable_model", False))
                             and str(res.get("source") or "") in {"keyword", "empty", "none"})
                if layer_off:
                    msg = await self._report_send(event, "mod_layer_off", variables,
                                                  "本群已关闭模型判定（仅关键词层），本次未命中词库，未做语义判定。")
                    if msg: yield msg
                elif bool(cfg.get("report_manual_review", False)):
                    if vid:
                        self.store.update_verdict_fields(vid, action="pending_review", executed=0, dry_run=0, skipped_reason="manual_review")
                    _mvars = {**variables, "记录ID": str(vid or ""), "成员": variables.get("user"), "初步结论": "未发现违规"}
                    msg = await self._report_send(event, "msg_report_manual_todo", _mvars,
                                                  f"模型初步结论：未发现违规。本群已开启「举报一律人工复核」，这条举报已转入人工复核队列（记录 #{vid or '-'}），请等待管理员进一步核实～")
                    if msg: yield msg
                    if bool(cfg.get("report_notify_admins", False)):
                        await self._notify_report_admins(gid, target, reason)
                elif bool(cfg.get("reply_when_clean", True)):
                    msg = await self._report_send(event, "mod_clean", variables, "未发现违规，感谢反馈。")
                    if msg: yield msg
            else:
                if bool(cfg.get("report_manual_review", False)):
                    if vid:
                        self.store.update_verdict_fields(vid, action="pending_review", executed=0, dry_run=0, skipped_reason="manual_review")
                    _mvars = {**variables, "记录ID": str(vid or ""), "成员": variables.get("user"),
                              "初步结论": f"自动审核未完成（{reason or '模型未返回结果'}）"}
                    msg = await self._report_send(event, "msg_report_manual_todo", _mvars,
                                                  f"模型初步结论：自动审核未完成（{reason or '模型未返回结果'}）。本群已开启「举报一律人工复核」，已转入人工复核队列（记录 #{vid or '-'}），请等待管理员进一步核实～")
                    if msg: yield msg
                    if bool(cfg.get("report_notify_admins", False)):
                        await self._notify_report_admins(gid, target, reason)
                else:
                    msg = await self._report_send(event, "mod_failed", variables,
                                                  f"审核暂时不可用（{reason or '模型未返回结果'}），已记入审核记录。")
                    if msg: yield msg
        except Exception as exc:
            _eb, _eg = self._scope_parts(gid)
            self._ctx_log("ERROR", "report", "failed", bot=_eb, group=_eg, result="error",
                          content=f"举报审核异常：{type(exc).__name__}: {str(exc)[:160]}",
                          detail=f"msg_id={mid[-12:] if mid else '-'} error={type(exc).__name__}: {str(exc)[:160]}")
            _fvid = 0
            try:
                _fvid = self.store.record_verdict(
                    gid, "needs_model", user_id=uid, source="report:error", matched=[],
                    reason=f"审核异常：{type(exc).__name__}: {str(exc)[:140]}", action="failed",
                    content_text=text or "[图片]", msg_id=mid, reporter=sender,
                    target_name=str(target.get("username") or ""))
            except Exception:
                pass
            try:
                _fm = await self._report_send(event, "mod_failed",
                                              {"error": f"{type(exc).__name__}: {str(exc)[:80]}", "reason": "审核处理异常"},
                                              f"审核处理异常，已记录（#{_fvid or '-'}），请稍后重试或联系管理员。")
                if _fm: yield _fm
            except Exception:
                pass
        finally:
            try:
                if mid and hasattr(self, "_report_pending"):
                    self._report_pending.discard((gid, mid))
            except Exception:
                pass
    async def _impl_cmd_records(self, event: AstrMessageEvent, action: str = "判定", *raw_args):
        """中文说明：命令：查询审核判定/处罚记录，按权限限制范围。"""
        if self.store is None:
            yield event.plain_result("SQLite 不可用，当前为维护模式。"); return
        gid = self._event_gid(event)
        args = [str(x) for x in raw_args if str(x or "").strip()]
        sub = str(action or "判定")
        is_admin = self._is_admin(event)
        sender = str(event.get_sender_id() or "")
        if not is_admin:
            try: _cdmap = self._records_cd
            except AttributeError:
                self._records_cd = {}; _cdmap = self._records_cd
            now_cd = time.time(); _ck = (gid, sender)
            if now_cd - float(_cdmap.get(_ck) or 0) < 5.0:
                _m = await self._report_send(event, "msg_records_cooldown", {}, "查询太频繁，请 5 秒后再试。")
                if _m: yield _m
                return
            _cdmap[_ck] = now_cd
        if sub in {"判定", "记录", ""} or sub == "我的":
            if not is_admin and sub != "我的":
                _m = await self._report_send(event, "msg_records_need_mine", {}, "普通成员请用：/群管 记录 我的 [关键词]")
                if _m: yield _m
                return
            # 解析目标成员 @mention/openid/昵称，剩余 token 作为关键词
            from ...core.common import member_display_name
            _mentions = self._extract_mentions(event) if hasattr(self, "_extract_mentions") else []
            target_uid = ""; kw_tokens = []
            for tok in args:
                t = str(tok or "").strip()
                if not t: continue
                if t.startswith("@"):
                    if not target_uid and _mentions:
                        _mid = _mentions[0].get("id") or _mentions[0].get("user_id") or ""
                        if _mid: target_uid = str(_mid)
                    if not target_uid:
                        try:
                            _u, _err = self._resolve_member(event, gid, t)
                            if _u and not _err: target_uid = str(_u)
                        except Exception:
                            pass
                    continue
                if not target_uid and (len(t) >= 16 and all(ch in "0123456789abcdefABCDEF" for ch in t)):
                    target_uid = t; continue
                kw_tokens.append(t)
            q = " ".join(kw_tokens).lower()
            rows = self.store.recent_verdicts(gid, 100)
            if sub == "我的" or not is_admin:
                rows = [r for r in rows if str(r.get("user_id") or "") == sender]
            elif target_uid:
                rows = [r for r in rows if str(r.get("user_id") or "") == target_uid]
            if q:
                rows = [r for r in rows if q in (str(r.get("content_text") or "") + str(r.get("reason") or "") + str(r.get("matched_json") or "")).lower()]
            if not rows:
                _scope = "当前群" if is_admin else "当前群/本人"
                _m = await self._report_send(event, "msg_records_empty", {"覆盖范围": _scope}, "没有符合条件的判定记录。")
                if _m: yield _m
                return
            lines = [f"判定记录（{len(rows)} 条，最多显示 15 条）："]
            for r in rows[:15]:
                snippet = str(r.get("content_text") or "").replace("\n", " ")[:40]
                _uid = str(r.get("user_id") or "")
                _mem = None
                try: _mem = self.store.get_member(gid, _uid)
                except Exception: _mem = None
                _who = member_display_name(_mem, _uid)
                lines.append(f"#{r['id']} {r['ts']} {r['result']}/{r.get('source') or '-'} {_who} {r.get('reason') or '-'} | {snippet}")
            _m = await self._report_send(event, "msg_records_table", {"表格": "\n".join(lines[1:]), "覆盖范围": "当前群" if is_admin else "仅本人"}, "\n".join(lines))
            if _m: yield _m
            return
        if sub in {"禁言", "撤回", "踢人"}:
            mapping = {"禁言": "mute", "撤回": "recall", "踢人": "kick"}
            from ...core.common import member_display_name
            rows = [p for p in self.store.list_penalties(gid) if p.get("action_type") == mapping[sub]]
            _tuid = ""
            _ms2 = self._extract_mentions(event) if hasattr(self, "_extract_mentions") else []
            if args and str(args[0]).startswith("@"):
                if _ms2: _tuid = str(_ms2[0].get("id") or "")
                else:
                    try:
                        _u2, _e2 = self._resolve_member(event, gid, args[0])
                        if _u2 and not _e2: _tuid = str(_u2)
                    except Exception: pass
            if not is_admin:
                rows = [p for p in rows if str(p.get("user_id") or "") == sender]
            elif _tuid:
                rows = [p for p in rows if str(p.get("user_id") or "") == _tuid]
            if not rows:
                _m = await self._report_send(event, "msg_records_empty", {"覆盖范围": sub}, f"没有{sub}记录。")
                if _m: yield _m
                return
            _plines = []
            for r in rows[:15]:
                _puid = str(r.get("user_id") or "")
                _pm = None
                try: _pm = self.store.get_member(gid, _puid)
                except Exception: _pm = None
                _pwho = member_display_name(_pm, _puid)
                _t = now_local().strftime('%Y-%m-%d %H:%M') if not r.get('created_at') else __import__('datetime').datetime.fromtimestamp(float(r.get('created_at') or 0), now_local().tzinfo).strftime('%Y-%m-%d %H:%M')
                _plines.append(f"#{r['id']} {_t} {_pwho} {r.get('status')} {r.get('reason') or '-'} verdict={r.get('verdict_id') or 0}")
            lines = _plines
            _m = await self._report_send(event, "msg_records_table", {"表格": "\n".join(lines), "覆盖范围": sub}, f"{sub}记录：\n" + "\n".join(lines))
            if _m: yield _m
            return
        if sub == "详情" and args:
            try: vid = int(args[0])
            except ValueError:
                yield event.plain_result("用法：/群管 记录 详情 <判定ID>"); return
            row = self.store.get_verdict(vid)
            if not row or row.get("group_id") != gid:
                _m = await self._report_send(event, "msg_records_not_found", {}, "记录不存在或不属于当前群。")
                if _m: yield _m
                return
            if not is_admin and str(row.get("user_id") or "") != sender:
                _m = await self._report_send(event, "msg_records_detail_denied", {}, "只能查看自己的记录详情。")
                if _m: yield _m
                return
            pens = self.store.list_penalties_by_verdict(gid, vid)
            pen_text = "、".join(f"{p['action_type']}#{p['id']}({p['status']})" for p in pens) or "-"
            detail = (f"判定 #{row['id']}｜{row['ts']}｜{row['result']}｜来源 {row.get('source') or '-'}\n"
                      f"对象：{row.get('user_id') or '-'}｜类别：{row.get('category_code') or '-'} {row.get('category_public') or ''}｜严重度：{row.get('severity') or '-'}\n理由：{row.get('reason') or '-'}\n命中：{','.join(row.get('matched') or []) or '-'}\n"
                      f"动作：{row.get('action') or '-'}｜处罚：{pen_text}\n内容：{str(row.get('content_text') or '')[:500]}\nToken：{row.get('total_tokens') or 0}")
            _m = await self._report_send(event, "msg_records_detail", {"编号": row["id"], "详情": detail, "覆盖范围": "当前群"}, detail)
            if _m: yield _m
            return
        if sub == "汇总":
            if not is_admin:
                _m = await self._report_send(event, "msg_records_summary_denied", {}, "汇总仅管理员可用。")
                if _m: yield _m
                return
            ov = self.stats.group_overview(gid) if self.stats else {}
            today = self.store.count_verdicts_today(gid)
            summary_text = (f"【本群汇总】成员 {ov.get('members', 0)}（在群 {ov.get('active_members', 0)}）｜群规 {ov.get('rules', 0)}\n"
                            f"判定 {ov.get('verdicts', 0)}（违规 {ov.get('violations', 0)}）｜今日 {today.get('total', 0)}（违规 {today.get('violation', 0)}）｜待审批 {ov.get('pending_approvals', 0)}")
            _m = await self._report_send(event, "msg_records_summary", {"摘要": summary_text, "覆盖范围": "当前群"}, summary_text)
            if _m: yield _m
            return
        yield event.plain_result("用法：/群管 记录 判定 [关键词]｜我的｜禁言|撤回|踢人｜详情 <id>｜汇总")
    async def _impl_cmd_appeal(self, event: AstrMessageEvent, *raw_args):
        """中文说明：命令：提交处罚申诉。"""
        if self.store is None or self.appeals is None:
            yield event.plain_result("SQLite 不可用，当前为维护模式。"); return
        gid = self._event_gid(event)
        args = [str(x) for x in raw_args if str(x or "").strip()]
        a = args[0] if args else ""; b = args[1] if len(args) > 1 else ""
        sub = str(a or "").strip()
        sender = str(event.get_sender_id() or "")
        if sub in {"列表", "查看", "list"} or not args:
            if not self._is_admin(event):
                yield event.plain_result("仅管理员可以查看申诉列表。"); return
            rows = self.store.list_appeals(gid, "pending")
            if not rows:
                yield event.plain_result("当前没有待处理申诉。"); return
            lines = [f"待处理申诉（{len(rows)} 条）："]
            for r in rows[:15]:
                _auid = str(r.get('user_id') or '')
                _am = None
                try: _am = self.store.get_member(gid, _auid)
                except Exception: _am = None
                _awho = member_display_name(_am, _auid)
                lines.append(f"#{r['id']} 判定#{r.get('verdict_id') or 0} {_awho} 理由：{str(r.get('reason') or '-')[:60]}")
            lines.append("处理：/群管 申诉 通过 <id>｜/群管 申诉 驳回 <id>")
            yield event.plain_result("\n".join(lines)); return
        if sub in {"通过", "驳回", "处理"}:
            if not self._is_admin(event):
                yield event.plain_result("仅管理员可以处理申诉。"); return
            if len(args) < 2:
                yield event.plain_result("用法：/群管 申诉 通过|驳回 <申诉ID>"); return
            try: aid = int(args[1])
            except ValueError:
                yield event.plain_result("申诉 ID 无效。"); return
            result = "accepted" if sub != "驳回" else "rejected"
            client = self._qq_client_for_event(event)
            res = await self.appeals.resolve_and_revoke(aid, result, sender, client)
            if not res:
                _m = await self._report_send(event, "msg_appeal_failed", {}, "申诉不存在或已处理。")
                if _m: yield _m
                return
            _key = "msg_appeal_accepted" if result == "accepted" else "msg_appeal_rejected"
            _ap_row = self.store.get_appeal(aid) or {}
            _v_row = self.store.get_verdict(int(_ap_row.get("verdict_id") or 0)) or {}
            _tname = str(_v_row.get("target_name") or _ap_row.get("user_id") or "")
            from ...core.common import format_operator_markup
            _vars = {"判定依据": f"申诉 #{aid} 复核维持" if result != "accepted" else f"申诉 #{aid} 复核通过",
                     "原因": "维持原处罚" if result != "accepted" else "申诉通过，撤销原处罚",
                     "编号": aid, "记录编号": _ap_row.get("verdict_id") or aid, "成员昵称": _tname,
                     "操作人": format_operator_markup(event)}
            _fb = ("已通过申诉并撤销对应处罚。" if result == "accepted" else "已驳回申诉。")
            _m = await self._report_send(event, _key, _vars, _fb)
            if _m: yield _m
            return
        try: vid = int(sub)
        except ValueError:
            yield event.plain_result("用法：/群管 申诉 <判定ID> [理由]"); return
        cfg = self.store.all_group_settings(gid)
        if not bool(cfg.get("appeal_enabled", False)):
            yield event.plain_result("本群未开启申诉。"); return
        verdict = self.store.get_verdict(vid)
        if not verdict or verdict.get("group_id") != gid:
            yield event.plain_result("判定记录不存在或不属于当前群。"); return
        if str(verdict.get("user_id") or "") != sender:
            _m = await self._report_send(event, "msg_appeal_not_self", {}, "只能申诉自己的处罚记录。")
            if _m: yield _m
            return
        if str(verdict.get("source") or "").startswith("report") and not bool(cfg.get("report_allow_appeal", True)):
            yield event.plain_result("本群举报产生的处罚不允许申诉。"); return
        pens = self.store.list_penalties_by_verdict(gid, vid)
        for p in pens:
            at = str(p.get("action_type") or "")
            if at == "mute" and not bool(cfg.get("appeal_allow_mute", True)):
                yield event.plain_result("本群不允许申诉禁言处罚。"); return
            if at == "recall" and not bool(cfg.get("appeal_allow_recall", True)):
                yield event.plain_result("本群不允许申诉撤回处罚。"); return
        max_day = int(cfg.get("appeal_max_per_day") or 5)
        if self.store.count_user_appeals_today(gid, sender) >= max_day:
            _m = await self._report_send(event, "msg_appeal_limit", {}, f"今日申诉次数已达上限（{max_day}）。")
            if _m: yield _m
            return
        reason = " ".join(args[1:])[:500]
        aid = self.appeals.create(gid, sender, reason, vid)
        if self.store: self.store.audit("INFO", "appeal", f"create id={aid} verdict={vid}")
        _m = await self._report_send(event, "msg_appeal_pending", {"编号": aid}, f"已提交申诉 #{aid}，等待管理员复核。")
        if _m: yield _m
    async def _impl_cmd_appeals_list(self, event: AstrMessageEvent):
        """中文说明：命令：查看待处理/历史申诉列表。"""
        if not self._is_admin(event):
            yield event.plain_result('仅管理员可以查看申诉列表。')
            return
        else:
            if self.store is None:
                yield event.plain_result('SQLite 不可用，当前为维护模式。')
                return
            else:
                rows = self.store.list_appeals(self._event_gid(event), 'pending')
                if not rows:
                    yield event.plain_result('当前没有待处理申诉。')
                    return
                else:
                    _gid2 = self._event_gid(event)
                    lines = [f'待处理申诉（{len(rows)} 条）：']
                    for r in rows[:15]:
                        _auid = str(r.get('user_id') or '')
                        _am = None
                        try: _am = self.store.get_member(_gid2, _auid)
                        except Exception: _am = None
                        _awho = member_display_name(_am, _auid)
                        lines.append(f"#{r['id']} 判定#{r.get('verdict_id') or 0} {_awho} 理由：{str(r.get('reason') or '-')[:60]}")
                    yield event.plain_result('\n'.join(lines))
    async def _impl_cmd_admin_register(self, event: AstrMessageEvent, *raw_args):
        """中文说明：命令：登记/取消本群管理员，供提醒和权限判断使用。"""
        _all = [str(x) for x in raw_args if str(x or "").strip()]
        a = _all[0] if _all else ""; b = _all[1] if len(_all) > 1 else ""
        if not self._is_admin(event):
            yield event.plain_result("仅管理员可以管理审核提醒名单。"); return
        if self.store is None:
            yield event.plain_result("SQLite 不可用，当前为维护模式。"); return
        gid = self._event_gid(event)
        sender = str(event.get_sender_id() or "")
        sub = str(a or "").strip()
        if sub in {"列表", "查看", "list"}:
            rows = self.store.list_admins(gid)
            if not rows:
                _m = await self._report_send(event, "mod_admin_list_empty", {}, "本群审核提醒名单为空。")
                if _m: yield _m
                return
            _regrows = []
            for _r in rows[:20]:
                _rm = None
                try: _rm = self.store.get_member(gid, str(_r.get("user_id") or ""))
                except Exception: _rm = None
                _regrows.append(member_display_name(_rm, str(_r.get("user_id") or "")))
            _names = "、".join(_regrows)
            _m = await self._report_send(event, "mod_admin_list", {"次数": len(rows), "管理员列表": _names, "列表": _names}, "审核提醒名单：" + _names)
            if _m: yield _m
            return
        if sub in {"取消", "移除", "注销"}:
            if b or self._extract_mentions(event):
                target, _merr = self._resolve_member(event, gid, b or "")
                if not target:
                    yield event.plain_result(_merr or "未找到要取消的管理员。")
                    return
            else:
                target = sender
            ok = self.store.remove_admin(gid, target)
            cnt = len(self.store.list_admins(gid))
            _m = await self._report_send(event, "mod_admin_unregistered" if ok else "mod_admin_not_registered",
                                         {"成员": target, "次数": cnt}, "已从名单移除。" if ok else "不在名单中。")
            if _m: yield _m
            return
        self.store.add_admin(gid, sender, "admin")
        cnt = len(self.store.list_admins(gid))
        self.store.audit("INFO", "admins", f"register tail={sender[-6:]}")
        _m = await self._report_send(event, "mod_admin_registered", {"成员": sender, "次数": cnt},
                                     f"已登记到本群审核提醒名单（共 {cnt} 人）。")
        if _m: yield _m
        try:
            cfg_adm = self.store.all_group_settings(gid)
            if not bool(cfg_adm.get("report_notify_admins", False)):
                _o = await self._report_send(event, "mod_admin_register_off", {}, "提示：本群未开启「举报提醒管理员」，登记已保存，但暂时不会收到 @。")
                if _o: yield _o
        except Exception:
            pass
