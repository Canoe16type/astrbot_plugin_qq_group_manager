/* pages/overview.js —— 总览页（全局作用域）。
 * 职责：全部群汇总统计 / 近 7 天趋势 / 待办与自检异常摘要；不做任何单群设置。
 * 顶部「当前群速览」选择只驱动页面下方只读参考块（stats/group），不参与上方任何全局数字。
 * 视觉：指标卡（真实数值 + 真实比例）→ 7 日趋势（含合计/峰值）→ 自检进度与状态网格 → 待办快捷卡。
 * 所有数字均来自下列接口字段，页面不编造健康分或假指标：
 *   status / stats/overview / stats/daily·days=7 / diagnostics / stats/group(group_id) / todo/list(group_id,limit=1 取 total)
 * 契约：export async function render(v, ctx)，ctx = { S, navigate(pageId), renderPage }。
 */
import { apiGet } from '../api.js';
import {
  $, esc, table, trendChart, pill, statCard, progressBar, emptyState, copyBtn, skeletonBlock,
} from '../ui.js';
import { S, REC_STATE } from '../state.js';
import { groupScopeText, scopeSection, scopeTag } from '../scope.js';

/* 自检项状态 → 胶囊（图标 + 色点 + 文字） */
function checkPill(status) {
  const s = String(status || '').toLowerCase();
  if (s === 'ok') return pill('正常', 'ok');
  if (s === 'warn') return pill('警告', 'warn');
  return pill(s === 'error' || s === 'fail' ? '异常' : (s || '未知'), 'err');
}
function checkIcon(status) {
  const s = String(status || '').toLowerCase();
  return s === 'ok' ? '✔' : (s === 'warn' ? '!' : '⚠');
}

export async function render(v, ctx) {
  const gid = S.groupId;
  // 先给骨架，避免接口慢时整页空白（骨架会被下面的真实内容整体替换）
  v.innerHTML = `<div class="page-title"><h2>总览</h2><p>全部群汇总统计、近 7 天趋势、待办与自检异常摘要（不展示虚假健康分）</p></div>
    <div class="panel">${skeletonBlock(4)}</div>`;
  const [st, ov, daily, diag, gstats, todo] = await Promise.all([
    apiGet('status'), apiGet('stats/overview'), apiGet('stats/daily', { days: 7 }), apiGet('diagnostics'),
    gid ? apiGet('stats/group', { group_id: gid }).catch(() => ({})) : Promise.resolve({}),
    gid ? apiGet('todo/list', { group_id: gid, limit: 1 }).catch(() => ({})) : Promise.resolve({}),
  ]);
  const s = ov.stats || {};
  const checks = diag.checks || [];
  const bad = checks.filter(c => c.status !== 'ok');
  const scPassed = Number(st.selfcheck?.passed ?? 0), scTotal = Number(st.selfcheck?.total ?? 0);
  const todoTotal = Number(todo.total ?? (Array.isArray(todo.items) ? todo.items.length : 0)) || 0;
  const gsData = gstats.stats || {};
  // 待审批入群申请与审批页保持一致：有当前群时取当前群待审批数；无群时取全部群汇总
  const pendingApprovals = gid ? Number(gsData.pending_approvals ?? 0) : Number(s.pending_approvals ?? 0);
  const pendingScopeLabel = gid ? '当前群待审批' : '全部群待审批';
  // 待人工复核与待办页签同口径：选群取当前群，未选群取全部群汇总
  const pendingReviews = gid ? Number(gsData.pending_reviews ?? 0) : Number(s.pending_reviews ?? 0);
  const reviewScopeLabel = gid ? '当前群待人工复核' : '全部群待人工复核';
  const pendingReviewItems = gid ? Number(gsData.pending_reviews ?? 0) : Number(s.pending_reviews ?? 0);
  const dailyRows = daily.stats || [];

  /* ---------- 指标卡（真实字段） ---------- */
  const metrics = [
    { k: '群聊记录', v: s.groups ?? 0, sub: '已进入数据库的群', icon: '▦' },
    { k: '成员档案', v: s.members ?? 0, sub: `其中在群 ${s.active_members ?? 0}`, icon: '◎',
      bar: (Number(s.members) > 0 ? { value: s.active_members ?? 0, max: s.members, display: `在群 ${Math.round((Number(s.active_members) || 0) / Number(s.members) * 100)}%` } : null) },
    { k: '今日消息', v: s.messages_today ?? 0, sub: `活跃群 ${s.active_groups_today ?? 0}`, icon: '≡' },
    { k: '待审批', v: pendingApprovals, sub: pendingScopeLabel, icon: '⌁', tone: (pendingApprovals ? 'warn' : '') },
    { k: '待人工复核', v: pendingReviews, sub: reviewScopeLabel, icon: '☑', tone: (pendingReviews ? 'warn' : '') },
    { k: '待申诉', v: s.pending_appeals ?? 0, sub: '待处理申诉', icon: '⚖', tone: (s.pending_appeals ? 'warn' : '') },
    { k: '违规 / 处罚', v: `${s.violations ?? 0} / ${s.penalties ?? 0}`, sub: `判定合计 ${s.verdicts ?? 0}`, icon: '⚠' },
  ];

  /* ---------- 待办快捷卡（全部来自真实字段；点击跳到对应页签） ---------- */
  const quickCards = [
    { page: 'approval', tab: '', n: pendingApprovals, t: '待审批入群申请', d: pendingScopeLabel + '加入申请', ic: '⌁', tone: (pendingApprovals ? 'warn' : '') },
    { page: 'records', tab: 'appeals', n: s.pending_appeals ?? 0, t: '待处理申诉', d: '记录与申诉 · 申诉页签', ic: '⚖', tone: (s.pending_appeals ? 'warn' : '') },
    { page: 'records', tab: 'todo', n: pendingReviews, t: '待人工复核', d: '记录与申诉 · 待办页签（可提醒/撤回/禁言/忽略）', ic: '☑', tone: (pendingReviews ? 'warn' : '') },
    { page: 'system', tab: '', n: bad.length, t: '自检异常项', d: bad.length ? '到系统页查看详情' : '全部检查项正常', ic: '⚠', tone: (bad.length ? 'err' : 'ok') },
  ];
  const quickHtml = `<div class="qgrid">${quickCards.map(q => {
    const dis = !q.n ? ' disabled' : '';
    return `<button type="button" class="qcard${q.tone ? ' tone-' + esc(q.tone) : ''}" data-ov-go="${esc(q.page)}"${q.tab ? ` data-ov-tab="${esc(q.tab)}"` : ''}${dis}>`
      + `<span class="qc-ic" aria-hidden="true">${esc(q.ic)}</span>`
      + `<span class="qc-txt"><span class="qc-t">${esc(q.t)}</span><span class="qc-d">${esc(q.d)}</span></span>`
      + `<span class="qc-n">${esc(q.n)}</span></button>`;
  }).join('')}</div>`;

  const reviewBanner = pendingReviews > 0
    ? `<div class="panel" style="border-color:var(--warn);display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
        <div><b>有 ${esc(pendingReviews)} 条判定等待人工复核</b><div class="muted small">${esc(reviewScopeLabel)}；可到「记录与申诉 → 待办」查看原内容并对该成员执行仅提醒 / 撤回 / 禁言 / 撤回并禁言 / 忽略。</div></div>
        <button type="button" class="btn primary small" data-ov-go="records" data-ov-tab="todo">立即去复核 →</button>
      </div>` : '';

  /* ---------- 自检：进度条 + 状态网格 ---------- */
  const checksHtml = checks.length
    ? `<div class="chk-grid">${checks.map(c => {
        const stt = String(c.status || '').toLowerCase();
        const cls = stt === 'ok' ? 'ok' : (stt === 'warn' ? 'warn' : 'err');
        return `<div class="chk-item ${cls}"><span class="chk-ic" aria-hidden="true">${esc(checkIcon(c.status))}</span>`
          + `<span class="chk-txt"><span class="chk-t">${esc(c.title || '检查项')}</span>`
          + (c.detail ? `<span class="chk-d">${esc(c.detail)}</span>` : '')
          + `</span>${checkPill(c.status)}</div>`;
      }).join('')}</div>`
    : emptyState('暂无自检结果', '/diagnostics 未返回检查项', '', '◌');

  /* ---------- 当前群速览（只读，字段全部来自 stats/group） ---------- */
  const gs = (gstats && gstats.stats) || {};
  const quick = !gid ? '' : scopeSection('group', '当前群', `当前群速览 · ${groupScopeText()}`,
    '只读参考，随顶部「当前群速览」切换；不参与上方全局汇总', `<div class="panel">
      <div class="cards cards-compact">
        ${[['成员档案', gs.members, '◎'], ['在群成员', gs.active_members, '◉'], ['待审批申请', gs.pending_approvals, '⌁'],
           ['判定总数', gs.verdicts, '◇'], ['违规判定', gs.violations, '⚠'], ['群规条数', gs.rules, '▤']]
          .map(([k, val, ic]) => `<div class="card"><div class="k"><span class="cm-ic" aria-hidden="true">${ic}</span>${esc(k)}</div><div class="v">${esc(val ?? 0)}</div><div class="s">当前群</div></div>`).join('')}
      </div>
      <div class="grid2" style="margin-top:12px">
        <div>${progressBar(gs.active_members ?? 0, gs.members ?? 0, { label: '在群成员占成员档案比例', tone: 'ok', display: (Number(gs.members) > 0 ? `${gs.active_members ?? 0} / ${gs.members}` : '—') })}</div>
        <div>${progressBar(gs.violations ?? 0, gs.verdicts ?? 0, { label: '违规判定占判定总数比例', tone: 'warn', display: (Number(gs.verdicts) > 0 ? `${gs.violations ?? 0} / ${gs.verdicts}` : '—') })}</div>
      </div>
      <div class="row" style="margin:12px 0 0">
        <button class="btn ghost small" id="ovGoMod" type="button">查看本群内容审核 →</button>
        <span class="muted small">本块只读；单群设置请在对应群级页签修改。</span>
      </div>
    </div>`);

  v.innerHTML = `<div class="page-title"><h2>总览</h2><p>全部群汇总统计、近 7 天趋势、待办与自检异常摘要（不展示虚假健康分）</p></div>
    <div class="cards">${metrics.map(m => statCard(m)).join('')}</div>
    <div class="panel">
      <h3>待办与异常快捷入口 ${scopeTag('global', '全局')}</h3>
      ${reviewBanner}${quickHtml}
    </div>
    <div class="grid2">
      <div class="panel"><h3>近 7 天流量与处置 ${scopeTag('global', '全局')}</h3>
        ${trendChart(dailyRows)}
        <details class="mini-fold">
          <summary>查看每日明细表（${dailyRows.length} 天）</summary>
          <div class="mini-fold-body">${table([
            { label: '日期', key: 'date' }, { label: '群消息', key: 'messages' }, { label: '活跃群', key: 'active_groups' },
            { label: '判定', key: 'verdicts' }, { label: '违规', key: 'violations' }, { label: '处罚', key: 'penalties' },
          ], dailyRows, '暂无日统计')}</div>
        </details>
      </div>
      <div class="panel"><h3>运行与自检 ${scopeTag('global', '全局')}</h3>
        <div class="row">
          ${pill(st.maintenance ? '维护模式' : '运行正常', st.maintenance ? 'warn' : 'ok')}
          ${pill('v' + (st.version || '-'), 'info', { icon: '⎔' })}
          <span class="badge">自检 ${esc(scPassed)}/${esc(scTotal)}</span>
        </div>
        ${progressBar(scPassed, scTotal, { label: '自检通过进度', tone: bad.length ? 'warn' : 'ok', display: `${scPassed} / ${scTotal}` })}
        <div style="margin-top:10px">${checksHtml}</div>
        ${bad.length ? `<p class="muted small" style="margin:10px 0 0">存在 ${bad.length} 个非 ok 检查项，请到「系统」页查看并处理。</p>` : ''}
        ${st.python ? `<div class="row" style="margin:8px 0 0"><span class="muted small">运行环境：Python ${esc(st.python)}</span>${copyBtn(`QGM² ${st.version || ''} · Python ${st.python}`, '复制环境信息', 'small ghost')}</div>` : ''}
      </div>
    </div>
    ${quick}`;

  // “查看本群内容审核”跳转由 app.js 通过 ctx.navigate 提供，避免页面模块反向依赖 app.js
  $('#ovGoMod', v)?.addEventListener('click', () => { if (ctx && ctx.navigate) ctx.navigate('moderation'); });
  // 待办快捷卡：切到目标页（记录与申诉会先切到对应子页签，再交给 app.js 路由）
  v.querySelectorAll('[data-ov-go]').forEach(btn => btn.addEventListener('click', () => {
    if (btn.disabled) return;
    const page = btn.dataset.ovGo, tab = btn.dataset.ovTab || '';
    if (tab) REC_STATE.tab = tab;
    if (ctx && ctx.navigate) ctx.navigate(page);
  }));
}
