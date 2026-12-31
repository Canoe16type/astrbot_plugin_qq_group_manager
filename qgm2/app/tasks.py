"""后台任务 mixin。

包含入群申请轮询、定时日报、数据清理等周期任务。所有任务在遍历平台/群之前
都会先校验平台白名单和 QQ 官方平台类型，避免给未授权实例发消息。"""
from __future__ import annotations
from ..core.timeutil import now_local
from ..core.timeutil import now_iso
import asyncio
import time
from pathlib import Path
from ..adapters.astrbot.qq_api import QQAPIError
from ..adapters.astrbot.platforms import get_qq_client
from ..core.backup import backup_sqlite, prune_backups
from ..core.buttons import build_join_keyboard
from ..core.templates import render_variables
from ..core.common import _format_at, _format_verify_info


class BackgroundTasks:
    """类 BackgroundTasks：tasks 模块的数据/业务对象。"""
    async def _report_loop(self) -> None:
        try:
            while True:
                try:
                    await self._run_due_reports()
                    await self._run_periodic_jobs()
                except Exception:
                    pass
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            return None
    async def _run_periodic_jobs(self) -> None:
        if getattr(self, "_unloaded", False) or self.store is None:
            return
        else:
            settings = self._settings()
            # 运行时切换 enable_qq_event_hooks：关闭立即卸载已注入的 parser/client handler，重新开启再安装
            try:
                _hooks_on = bool(settings.get("enable_qq_event_hooks", True))
                if getattr(self, "_hooks_toggle_state", True) != _hooks_on:
                    if not _hooks_on:
                        from ..adapters.astrbot.qq_events import uninstall_qq_event_support
                        uninstall_qq_event_support()
                        self._ctx_log("INFO", "qq_events", "hooks_disabled", op="uninstall", result="ok", content="enable_qq_event_hooks=false，已卸载 QQ 事件钩子")
                    else:
                        from ..adapters.astrbot.qq_events import install_qq_event_support
                        install_qq_event_support(self, self.context)
                        self._ctx_log("INFO", "qq_events", "hooks_enabled", op="install", result="ok", content="enable_qq_event_hooks=true，已重新安装 QQ 事件钩子")
                    self._hooks_toggle_state = _hooks_on
            except Exception:
                pass
            # 严格隔离：没有任何机器人实例启用本插件时，不执行任何全局维护/上游/轮询任务
            if not self._any_platform_allowed():
                return
            try:
                hours = int(settings.get('lexicon_upstream_update_hours') or 0)
                url = str(settings.get('lexicon_upstream_url') or '').strip()
                if hours > 0 and url:
                        last = float(getattr(self, '_lexicon_last_fetch', 0) or 0)
                        if time.time() - last >= hours * 3600:
                            self._lexicon_last_fetch = time.time()
                            ok, info = await self._fetch_upstream_lexicon()
                            if ok:
                                self._ctx_log('INFO', 'lexicon', 'upstream_auto', result='ok', detail=f"name={info.get('name')} count={info.get('count')} enabled={info.get('enabled')}")
                            else:
                                self._ctx_log('WARN', 'lexicon', 'upstream_auto', result='failed', detail=str(info)[:160])
            except Exception as exc:
                self._ctx_log('WARN', 'lexicon', 'upstream_auto', result='error', detail=f'error={type(exc).__name__}')
            try:
                # 每 5 分钟检查一次数据目录累计占用上限
                _nowq = time.time()
                if _nowq - float(getattr(self, "_quota_last_check", 0) or 0) >= 300:
                    self._quota_last_check = _nowq
                    from ..core.storage_quota import enforce_storage_quota
                    _q = enforce_storage_quota(self.store, self.data_dir, getattr(self, "evidence", None), int(settings.get("storage_max_mb") or 0))
                    if _q.get("before") and (_q.get("logs") or _q.get("backups") or _q.get("evidence") or _q.get("audit") or _q.get("verdicts")):
                        self._ctx_log("INFO", "cleanup", "quota", result="ok",
                                      content=f"存储超限清理：{_q['before'] // 1024 // 1024}MB → {_q['after'] // 1024 // 1024}MB（上限 {_q.get('limit_mb')}MB）",
                                      detail=f"logs={_q.get('logs')} backups={_q.get('backups')} evidence={_q.get('evidence')} audit={_q.get('audit')} verdicts={_q.get('verdicts')}")
            except Exception as exc:
                self._ctx_log("WARN", "cleanup", "quota", result="error", detail=f"error={type(exc).__name__}: {str(exc)[:100]}")
            try:
                await self._run_approval_poll()
            except Exception as exc:
                self._log('WARN', 'approval', f'poll error={type(exc).__name__}: {str(exc)[:120]}', op='poll', result='error')
    async def _run_approval_poll(self) -> None:
        """轮询入群申请并发送审批通知；仅受一个设置 approval_poll_seconds 控制（0=关闭，>0=间隔秒，最小1）。"""
        if self.store is None:
            return
        settings = self._settings()
        poll = int(settings.get("approval_poll_seconds") or 0)
        if poll <= 0:
            return
        poll = max(1, poll)
        now = time.time()
        if not hasattr(self, "_approval_poll_last"):
            self._approval_poll_last = {}
        if now - float(self._approval_poll_last.get("_global", 0)) < poll:
            return
        self._approval_poll_last["_global"] = now
        for row in self.store.list_groups():
            if not row.get("enabled", 1):
                continue
            gid = str(row.get("group_id") or "")
            pid = str(row.get("platform_id") or "")
            _raw = str(row.get("raw_group_id") or gid.split("::", 1)[-1] or "")
            _umo = f"{pid}:GroupMessage:{_raw}" if _raw else ""
            if not gid or not pid or not self._is_plugin_allowed_for_platform(pid, _umo):
                continue
            cfg = self.store.all_group_settings(gid)
            # 审批功能与审批通知都关闭：不请求 QQ 接口、不累计待审批/日志
            if not self._approval_active(gid, cfg):
                continue
            client = get_qq_client(self.context, pid)
            if client is None:
                continue
            try:
                data = await client.get_join_requests(gid, limit=20)
            except QQAPIError as exc:
                self._ctx_log("WARN", "approval", "poll", bot=pid, group=str(gid), result="failed",
                              detail=f"code={exc.code} message={exc.message[:120]}")
                continue
            except Exception as exc:
                self._ctx_log("WARN", "approval", "poll", bot=pid, group=str(gid), result="error",
                              detail=f"error={type(exc).__name__}: {str(exc)[:120]}")
                continue
            rows = data.get("requests") or data.get("list") or []
            pending_rows = {str(x.get("member_openid") or ""): x for x in self.store.list_join_requests(gid, "pending")}
            new_rows = []; qq_items = {}
            for item in rows:
                oid = str(item.get("member_openid") or item.get("openid") or "")
                if not oid:
                    continue
                row_norm = {"member_openid": oid, "username": str(item.get("username") or ""),
                            "join_request_id": str(item.get("join_request_id") or item.get("id") or ""),
                            "verify_info": _format_verify_info(item.get("verify_info") or item.get("apply_info") or ""),
                            "risk_tips": str(item.get("risk_tips") or ""),
                            "apply_at": str(item.get("apply_at") or item.get("create_time") or now_iso())}
                qq_items[oid] = row_norm
                if oid not in pending_rows:
                    new_rows.append(row_norm)
            if new_rows:
                self.store.save_join_requests(gid, new_rows)
                pending_rows = {str(x.get("member_openid") or ""): x for x in self.store.list_join_requests(gid, "pending")}
            # 待通知 = QQ 当前仍 pending 且本地未通知过的申请（含之前发送失败/开关关闭留下的 pending，避免永久卡住）
            notify_rows = []
            for oid, item in qq_items.items():
                pr = pending_rows.get(oid)
                if pr and int(pr.get("notified") or 0) == 0:
                    notify_rows.append(item)
            if not new_rows and not notify_rows:
                # 无新申请时也保留可观测性：常规间隔每轮记 INFO；极短间隔（如 1 秒测试）每 10 轮记一次
                self._poll_empty_count = int(getattr(self, "_poll_empty_count", 0)) + 1
                if poll >= 30 or self._poll_empty_count % 10 == 0:
                    _b0, _g0 = self._scope_parts(gid)
                    self._ctx_log("INFO", "approval", "poll", bot=_b0, group=_g0, result="empty",
                                  detail=f"qq={len(qq_items)} notify={str(self._approval_notify_enabled(cfg, gid)).lower()}")
                continue
            # 群内审批通知只看本群 approval_notify_group；enable_approval 仅控制审批指令，不拦通知
            if notify_rows and self._approval_notify_enabled(cfg, gid):
                kb = None
                if bool(cfg.get("approval_notify_buttons", True)):
                    kb = build_join_keyboard(notify_rows[:5], permission=str(cfg.get("approval_button_permission") or "admin"),
                                             max_requests=int(cfg.get("approval_button_max_requests") or 3))
                tpl = self.store.resolve_template("msg_join_request_notify", gid)
                _lines = []
                _is_md = str(tpl.get("type") or "text") == "markdown"
                for _i, _r in enumerate(notify_rows[:5], 1):
                    _at = _format_at(str(_r.get("member_openid") or ""), str(_r.get("username") or ""), _is_md)
                    _vinfo = _format_verify_info(_r.get("verify_info"))
                    _lines.append(f"{_i}. {_at}" + (f"｜{_vinfo[:60]}" if _vinfo else ""))
                _vars_poll = await self._with_bot_vars({"group": gid, "count": len(notify_rows),
                                                          "user": str(notify_rows[0].get("username") or ""),
                                                          "列表": "\n".join(_lines), "list": "\n".join(_lines)}, pid, gid)
                _vars_poll = self._with_group_vars(_vars_poll, gid)
                text = render_variables(tpl.get("content", ""), _vars_poll)
                _sent = False
                if self.rate_limiter.allow_active(gid, 1):
                    try:
                        if kb:
                            try:
                                await client.send_group_message(gid, text, keyboard=kb, markdown=True)
                            except Exception as exc:
                                self._ctx_log("WARN", "approval", "notify", bot=pid, group=str(gid), result="keyboard_failed",
                                              detail=f"error={type(exc).__name__}: {str(exc)[:120]}; fallback={'markdown' if str(tpl.get('type') or '')=='markdown' else 'text'}")
                                if str(tpl.get("type") or "") == "markdown":
                                    await client.send_group_message(gid, text, markdown=True)
                                else:
                                    await client.send_group_message(gid, text)
                        else:
                            await client.send_group_message(gid, text)
                        _sent = True
                    except Exception as exc:
                        self._ctx_log("WARN", "approval", "poll_notify", bot=pid, group=str(gid), result="failed",
                                      detail=f"error={type(exc).__name__}: {str(exc)[:120]}")
                if _sent:
                    for _r in notify_rows:
                        try: self.store.mark_join_request_notified(gid, _r["member_openid"])
                        except Exception: pass
            _b, _g = self._scope_parts(gid)
            self._ctx_log("INFO", "approval", "poll", bot=_b, group=_g, result=("new" if new_rows else "polled"),
                          detail=f"qq={len(qq_items)} new={len(new_rows)} unnotified={len(notify_rows)} notify={str(bool(cfg.get('approval_notify_group', False))).lower()}")
    async def _run_due_reports(self) -> None:
        """检查并发送到点的群日报/审批日报。"""
        if self.store is None:
            return
        now = time.localtime()
        _nl = now_local()
        hm = _nl.strftime("%H:%M")
        day = _nl.strftime("%Y-%m-%d")
        for row in self.store.list_groups():
            gid = str(row.get("group_id") or "")
            if not gid or not row.get("enabled", 1):
                continue
            cfg = self.store.all_group_settings(gid)
            pid = str(row.get("platform_id") or "")
            _raw = str(row.get("raw_group_id") or gid.split("::", 1)[-1] or "")
            _umo = f"{pid}:GroupMessage:{_raw}" if _raw else ""
            if not pid or not self._is_plugin_allowed_for_platform(pid, _umo):
                continue
            client = get_qq_client(self.context, pid) if pid else None
            if client is None:
                continue
            if bool(cfg.get("report_daily_enabled", False)) and str(cfg.get("report_time") or "").strip() == hm:
                key = (gid, "daily", day)
                if not self._report_sent.get(key):
                    target = str(cfg.get("report_group") or "").strip() or gid
                    w = self.stats.window_stats(1, gid) if self.stats else {}
                    today = self.store.count_verdicts_today(gid)
                    variables = self._with_group_vars({"group": gid, "date": day, "count": today.get("total", 0),
                                 "rule": f"违规{today.get('violation', 0)}", "duration": f"处罚{w.get('penalties', 0)}",
                                 "action": f"消息{w.get('verdicts', 0)}"}, gid)
                    if await self._send_client_template(client, target, "msg_report_daily", variables):
                        self._report_sent[key] = True
                        self._ctx_log("INFO", "report", "daily_send", bot=pid or "-", group=gid, result="ok",
                                      detail=f"target={target} verdicts={today.get('total', 0)} violation={today.get('violation', 0)}")
                    else:
                        self._ctx_log("WARN", "report", "daily_send", bot=pid or "-", group=gid, result="failed",
                                      detail=f"target={target} reason=send_failed_or_rate_limited")
            if bool(cfg.get("approval_report_enabled", False)) and str(cfg.get("approval_report_time") or "").strip() == hm:
                key = (gid, "approval", day)
                if not self._report_sent.get(key):
                    target = str(cfg.get("approval_report_group") or "").strip() or gid
                    pending = self.store.list_join_requests(gid, "pending")
                    if self.rate_limiter.allow_active(target, 1):
                        try:
                            await client.send_group_message(target, f"【入群审批日报】{day}\n当前待审批：{len(pending)} 条")
                            self._report_sent[key] = True
                            self._ctx_log("INFO", "report", "approval_daily_send", bot=pid or "-", group=gid, result="ok",
                                          detail=f"target={target} pending={len(pending)}")
                        except Exception as exc:
                            self._ctx_log("WARN", "report", "approval_daily_send", bot=pid or "-", group=gid, result="failed",
                                          detail=f"target={target} error={type(exc).__name__}: {str(exc)[:120]}")
        # keep the in-memory sent map small
        if len(self._report_sent) > 2000:
            self._report_sent.clear()
    async def _cleanup_loop(self) -> None:
        try:
            while True:
                try:
                    interval = max(60, min(86400, int(self._settings().get('cleanup_interval_seconds') or 21600)))
                except Exception:
                    interval = 21600
                await asyncio.sleep(interval)
                try:
                    await self._run_cleanup_once()
                except Exception as exc:
                    self._log('WARN', 'cleanup', f'error={type(exc).__name__}: {str(exc)[:160]}', op='cleanup_run', result='failed')
        except asyncio.CancelledError:
            return None
    async def _run_cleanup_once(self) -> None:
        """定期清理过期日志、备份和旧记录。"""
        if getattr(self, "_unloaded", False) or self.store is None:
            return
        if not self._any_platform_allowed():
            return
        else:
            cfg = self._settings()
            self._ctx_log('INFO', 'cleanup', 'start', result='start', detail='scheduled_cleanup')
            detail = {}
            try:
                if self.evidence is not None:
                    detail['evidence'] = int((self.evidence.cleanup() or {}).get('removed') or 0)
            except Exception as exc:
                detail['evidence_err'] = type(exc).__name__
            try:
                detail['verdicts_old'] = int(self.store.prune_old_verdicts(int(cfg.get('verdict_retention_days') or 30)))
                detail['verdicts_trim'] = int(self.store.trim_verdicts(int(cfg.get('verdict_max_records') or 0)))
            except Exception as exc:
                detail['verdicts_err'] = type(exc).__name__
            try:
                detail['audit'] = int(self.store.prune_old_audit(int(cfg.get('audit_retention_days') or 90)))
            except Exception as exc:
                detail['audit_err'] = type(exc).__name__
            try:
                if getattr(self, 'day_log', None) is not None:
                    detail['log_files'] = int(self.day_log.prune(int(cfg.get('log_retention_days') or 14)))
            except Exception as exc:
                detail['log_files_err'] = type(exc).__name__
            try:
                bdir = Path(self.data_dir) / 'backups'
                if bool(cfg.get('auto_backup', True)):
                    info = backup_sqlite(self.store, bdir, kind='auto', reason='scheduled')
                    self._ctx_log('INFO', 'backup', 'auto_create', result='ok', detail=f"name={info.get('name')} size={info.get('size')}")
                pr = prune_backups(bdir, int(cfg.get('backup_retention_days') or 7), int(cfg.get('backup_max_count') or 20))
                detail['backup_pruned'] = int(pr.get('removed') or 0)
            except Exception as exc:
                detail['backup_err'] = f'{type(exc).__name__}:{str(exc)[:80]}'
                self._ctx_log('WARN', 'backup', 'auto_create', result='failed', detail=f'error={type(exc).__name__}: {str(exc)[:120]}')
            try:
                from ..core.storage_quota import enforce_storage_quota
                detail['quota'] = enforce_storage_quota(self.store, self.data_dir, getattr(self, 'evidence', None), int(cfg.get('storage_max_mb') or 0))
            except Exception as exc:
                detail['quota_err'] = type(exc).__name__
            self._ctx_log('INFO', 'cleanup', 'run', result='ok', detail=' '.join((f'{k}={v}' for k, v in detail.items())))
