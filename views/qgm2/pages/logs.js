/* pages/logs.js —— 日志页（全局作用域）：页面骨架 + 事件绑定，HTML 生成与数据加载在 ../logs.js。
 * 布局：审计日志为主区域（顶部操作 / 实时流控制 + 服务端筛选 + 按天分组列表）；
 * 运行日志与每日日志文件收进下方“运行诊断”折叠区（默认收起、展开按需加载，不做实时流）。
 * 进入页面只重置本页静态加载标记；审计实时流状态/暂停缓存/增量缓冲跨切页保留（不重置 LOG_STATE.live）。
 * 契约：export async function render(v, ctx)。
 */
import { apiGet, apiPost } from '../api.js';
import { $, esc, toast, uiConfirm } from '../ui.js';
import { LOG_STATE } from '../state.js';
import { scopeTag } from '../scope.js';
import {
  logLevelOptionsHtml, logCategoryOptionsHtml, logRunLevelOptionsHtml, logTsParts, resetLogFilters,
  loadLogsAudit, loadLogsRuntime, loadLogsFiles, renderAuditFromState, renderAuditLiveUi, startLogsAutoRefresh, stopLogsAutoRefresh,
  renderRunLogList, syncRunOnlyErrBtn, resetRunFilters, stopAuditLive, startAuditLive,
  applyAuditLiveEvent, applyAuditBanner, logToggleMsg,
} from '../logs.js';

export async function render(v, ctx) {
  LOG_STATE.audit.loaded = false;
  LOG_STATE.run.loaded = false; LOG_STATE.run.open = new Set();
  loadLogsFiles._loaded = false;
  v.innerHTML = `<div class="page-title"><h2>日志</h2><p>全局审计与运行日志（不区分机器人和群）：审计按天分组与清理，运行诊断折叠在下方</p></div>
    <section class="panel audit-panel" aria-label="全局审计日志">
      <div class="logs-sec-head">
        <h3>审计日志 ${scopeTag('global', '全局')}</h3>
        <span class="badge" id="auditCount">加载中…</span>
        <span class="sse-state" id="auditLiveState" data-state="stopped">已停止</span>
        <span class="logs-head-space"></span>
        <button class="btn small ghost" id="auditRefresh" type="button">刷新</button>
        <button class="btn small danger" id="auditClear" type="button">清空全部</button>
      </div>
      <div class="audit-live-bar">
        <button class="btn small" id="auditLiveToggle" type="button">开启实时流</button>
        <button class="btn small ghost" id="auditLivePause" type="button" disabled>暂停</button>
        <button class="btn small ghost" id="auditLiveClear" type="button" disabled>清空实时缓冲</button>
        <span class="muted small audit-live-hint">实时流仅推送审计事件（audit_log/stream），默认关闭</span>
      </div>
      <form class="audit-filter" id="auditFilter" autocomplete="off">
        <label class="afield"><span class="afield-k">级别</span><select id="afLevel">${logLevelOptionsHtml(LOG_STATE.level)}</select></label>
        <label class="afield"><span class="afield-k">分类</span><select id="afCategory">${logCategoryOptionsHtml(LOG_STATE.category)}</select></label>
        <label class="afield afield-q"><span class="afield-k">关键词</span><input id="afQ" type="search" placeholder="搜索内容/人员/动作/功能" value="${esc(LOG_STATE.q)}"></label>
        <label class="afield afield-date"><span class="afield-k">日期</span><input id="afDate" type="date" value="${esc(LOG_STATE.date)}"></label>
        <div class="afield-actions">
          <button class="btn small" id="afSubmit" type="submit">查询</button>
          <button class="btn small ghost" id="afReset" type="button">重置</button>
        </div>
      </form>
      <button class="audit-banner hidden" id="auditNewBanner" type="button"></button>
      <div class="audit-list" id="auditBody" aria-live="polite"></div>
    </section>
    <details class="panel logs-files run-diag-panel" id="runDiagPanel">
      <summary class="logs-files-sum run-diag-sum">
        <span>运行诊断</span>
        <span class="muted small" id="runlogCount">未加载</span>
        <span class="muted small run-diag-hint">全局运行日志与每日日志文件（展开后自动刷新）</span>
      </summary>
      <div class="run-diag-body">
        <div class="runlog-ctrl">
          <label class="afield"><span class="afield-k">级别</span><select id="runLevel">${logRunLevelOptionsHtml(LOG_STATE.run.level)}</select></label>
          <label class="afield afield-q"><span class="afield-k">关键词</span><input id="runQ" type="search" placeholder="过滤已加载运行日志" value="${esc(LOG_STATE.run.q)}"></label>
          <label class="afield run-limit-field"><span class="afield-k">条数</span><input id="runLimit" type="number" min="20" max="500" step="20" value="${esc(LOG_STATE.run.limit)}"></label>
          <div class="afield-actions runlog-actions">
            <button class="btn small ghost" id="runOnlyErr" type="button" aria-pressed="false">仅异常 (WARN/ERROR)</button>
            <button class="btn small" id="runLimitApply" type="button">重新加载</button>
            <button class="btn small ghost" id="runlogRefresh" type="button">刷新</button>
            <button class="btn small ghost" id="runMore" type="button">加载更多</button>
          </div>
        </div>
        <div class="runlog-list" id="runlogBody"></div>
        <details class="logs-files run-files" id="logFilesPanel">
          <summary class="logs-files-sum"><span>每日日志文件</span><span class="muted small" id="logFileCount"></span></summary>
          <div class="logfile-list" id="logFileList"><span class="muted small">展开后按需加载</span></div>
          <pre class="mono" id="logFileOut">选择日志文件查看内容</pre>
        </details>
      </div>
    </details>`;

  /* —— 审计筛选：参数全部走服务端 audit_log（level/category/q/date），不前端假筛选 —— */
  const applyFilter = async () => {
    LOG_STATE.level = $('#afLevel')?.value || '';
    LOG_STATE.category = $('#afCategory')?.value || '';
    LOG_STATE.q = ($('#afQ')?.value || '').trim();
    LOG_STATE.date = $('#afDate')?.value || '';
    await loadLogsAudit();
  startLogsAutoRefresh();
  };
  $('#auditFilter')?.addEventListener('submit', (e) => { e.preventDefault(); applyFilter(); });
  ['afLevel', 'afCategory', 'afDate'].forEach(id => $('#' + id)?.addEventListener('change', applyFilter));
  $('#afReset')?.addEventListener('click', async () => { resetLogFilters(); await loadLogsAudit(); });
  $('#auditRefresh')?.addEventListener('click', () => loadLogsAudit());

  /* —— 审计实时流：默认关闭，手动开启；唯一 SSE 通道订阅 audit_log/stream —— */
  $('#auditLiveToggle')?.addEventListener('click', async () => {
    if (LOG_STATE.live.active) stopAuditLive();
    else await startAuditLive();
  });
  $('#auditLivePause')?.addEventListener('click', () => {
    const st = LOG_STATE.live;
    if (!st.active) return;
    st.paused = !st.paused;
    if (!st.paused && st.pausedBuf.length) {
      const buf = st.pausedBuf; st.pausedBuf = [];
      buf.forEach(d => applyAuditLiveEvent(d));
    }
    renderAuditLiveUi();
  });
  $('#auditLiveClear')?.addEventListener('click', () => {
    // 只清前端实时流缓冲与提示条，不调用后端清理接口（库里的审计记录保持不动）
    LOG_STATE.audit.live = [];
    LOG_STATE.audit.newCount = 0;
    LOG_STATE.live.pausedBuf = [];
    applyAuditBanner();
    if (LOG_STATE.audit.loaded) renderAuditFromState();
    renderAuditLiveUi();
  });
  $('#auditNewBanner')?.addEventListener('click', () => loadLogsAudit());

  /* —— 清空全部：confirm 后传 {confirm:true, all:true}，后端要求必须带筛选字段或 all:true —— */
  $('#auditClear')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    if (!(await uiConfirm('确认清空全部审计日志？\n将删除所有日期的审计记录（不只是当前筛选结果），操作不可撤销。',
      '清空全部审计日志', '确认清空', '取消'))) return;
    btn.disabled = true;
    try {
      const x = await apiPost('audit_log/clear', { confirm: true, all: true });
      toast(`已清理 ${x.cleared ?? 0} 条审计日志`);
      // 库里已全部清理：同步清掉前端尚未落库的实时增量，避免清理后仍看到已删除的条目
      LOG_STATE.audit.live = [];
      LOG_STATE.audit.newCount = 0;
      await loadLogsAudit();
    } catch (err) { toast(err.message, true); }
    finally { btn.disabled = false; }
  });

  /* —— 审计列表事件委托：展开/折叠长消息、按天删除、错误重试、空态重置 —— */
  $('#auditBody')?.addEventListener('click', async (e) => {
    const t = e.target.closest('[data-toggle-msg],[data-del-date],[data-audit-retry],[data-audit-reset]');
    if (!t) return;
    if (t.hasAttribute('data-toggle-msg')) { logToggleMsg(t); return; }
    if (t.hasAttribute('data-audit-retry')) { await loadLogsAudit(); return; }
    if (t.hasAttribute('data-audit-reset')) { resetLogFilters(); await loadLogsAudit(); return; }
    const date = t.dataset.delDate; if (!date) return;
    // 按钮在 <details><summary> 内：阻止默认动作，避免点击删除时顺带折叠日期分组
    e.preventDefault(); e.stopPropagation();
    const ok = await uiConfirm(`确定删除 ${date} 当天的审计日志？\n只删除 ${date} 这一天审计日志（按后端记录的 YYYY-MM-DD 精确匹配），其他日期不受影响；操作不可撤销。`,
      '删除当天审计日志', '确认删除', '取消');
    if (!ok) return;
    t.disabled = true;
    try {
      // 按天删除载荷：{confirm:true, date:'YYYY-MM-DD'}（后端 substr(ts,1,10)=date 精确清理该日）
      const x = await apiPost('audit_log/clear', { confirm: true, date });
      toast(`已删除 ${date} 的 ${x.cleared ?? 0} 条审计日志`);
      // 仅移除该日期的前端实时增量，其余日期实时条目保持不动
      LOG_STATE.audit.live = LOG_STATE.audit.live.filter(r => logTsParts(r.ts).date !== date);
      await loadLogsAudit();
    } catch (err) { toast(err.message, true); t.disabled = false; }
  });

  /* —— 运行诊断：默认收起，首次展开才按需请求 logs?limit=N；筛选/仅异常全在前端过滤 —— */
  $('#runDiagPanel')?.addEventListener('toggle', (e) => {
    if (e.target !== e.currentTarget) return;
    if ($('#runDiagPanel')?.open && !LOG_STATE.run.loaded) loadLogsRuntime();
  });
  const applyRunFilter = () => {
    const st = LOG_STATE.run;
    st.level = $('#runLevel')?.value || 'ALL';
    st.q = ($('#runQ')?.value || '').trim();
    renderRunLogList();
  };
  $('#runLevel')?.addEventListener('change', applyRunFilter);
  $('#runQ')?.addEventListener('input', applyRunFilter);
  $('#runOnlyErr')?.addEventListener('click', () => {
    LOG_STATE.run.onlyErr = !LOG_STATE.run.onlyErr;
    syncRunOnlyErrBtn();
    renderRunLogList();
  });
  $('#runLimitApply')?.addEventListener('click', () => loadLogsRuntime($('#runLimit')?.value));
  $('#runlogRefresh')?.addEventListener('click', () => loadLogsRuntime());
  $('#runMore')?.addEventListener('click', () => {
    // 加载更多：limit 递增后再请求 logs?limit=...（后端按 limit 返回）
    const next = Math.min(500, (Number(LOG_STATE.run.limit) || 120) + 120);
    loadLogsRuntime(next);
  });
  $('#runlogBody')?.addEventListener('click', (e) => {
    const t = e.target.closest('[data-run-toggle],[data-runlog-retry],[data-run-reset]');
    if (!t) return;
    if (t.hasAttribute('data-runlog-retry')) { loadLogsRuntime(); return; }
    if (t.hasAttribute('data-run-reset')) { resetRunFilters(); return; }
    const item = t.closest('.runlog-item'); if (!item) return;
    const idx = Number(item.dataset.runIdx);
    const open = !LOG_STATE.run.open.has(idx);
    if (open) LOG_STATE.run.open.add(idx); else LOG_STATE.run.open.delete(idx);
    item.classList.toggle('is-open', open);
    const full = item.querySelector('.runlog-full'); if (full) full.hidden = !open;
    const sum = item.querySelector('.runlog-sum'); if (sum) sum.setAttribute('aria-expanded', open ? 'true' : 'false');
  });

  /* —— 每日日志文件：运行诊断最下方 details，展开时按需加载；GET logs/file?name=... 返回 {content} —— */
  $('#logFilesPanel')?.addEventListener('toggle', (e) => {
    if (e.target !== e.currentTarget) return;
    const panel = $('#logFilesPanel');
    if (panel && panel.open && !loadLogsFiles._loaded) loadLogsFiles();
  });
  $('#logFileList')?.addEventListener('click', async (e) => {
    if (e.target.closest('[data-files-retry]')) { loadLogsFiles(); return; }
    const b = e.target.closest('[data-log-file]'); if (!b) return;
    const out = $('#logFileOut'); if (!out) return;
    const name = b.dataset.logFile;
    out.textContent = '读取中…';
    try { const x = await apiGet('logs/file', { name }); out.textContent = x.content || '(空文件)'; }
    catch (err) { out.textContent = '失败：' + (err && err.message ? err.message : err); toast(err.message, true); }
  });

  syncRunOnlyErrBtn();
  renderAuditLiveUi();
  // 审计主区域先加载；运行诊断与日志文件在展开折叠区时才请求，避免无谓开销
  await loadLogsAudit();
}
