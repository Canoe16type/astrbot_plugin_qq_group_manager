/* app.js —— 控制台入口：bridge 初始化、主题、导航/PAGES、顶栏作用域 badge 与选择器、页面切换与 scope 处理。
 * 职责边界（本文件只做壳）：
 *  - 启动：initBridge() + 主题偏好 + 群/机器人列表；
 *  - 顶栏：侧栏导航（PAGES/NAV_GROUPS）、机器人/群选择器（含模板页未保存三选一）、刷新与主题按钮；
 *  - 路由：按 S.page 调用 pages/*.js 导出的 render(v, ctx)，切页不关闭审计 SSE（仅整页卸载时关闭）；
 *  - 作用域：applyScopeChrome() 由 ../scope.js 提供，SCOPE_CFG 在 state.js。
 * 页面内部逻辑分别在 pages/*.js、logs.js、templates.js、ui.js、scope.js、state.js 中，模块依赖单向无循环。
 */
import { initBridge, onContext, apiGet, apiPost } from './api.js';
import { $, esc, shortId, toast } from './ui.js';
import { setDisplayTimezone } from './ui.js';
import { stopLogsAutoRefresh } from './logs.js';
import { S, PAGES, NAV_GROUPS, SCOPE_CFG, TPL_STATE, LOG_STATE } from './state.js';
import { applyScopeChrome } from './scope.js';
import { stopAuditLive } from './logs.js';
import { tplDirtyChoice, tplSave, tplResetUnsaved } from './templates.js';
import { setDirtyChoice, setSave, setResetUnsaved, setHasUnsaved } from './settingsform.js';
import { render as renderOverview } from './pages/overview.js';
import { render as renderModeration } from './pages/moderation.js';
import { render as renderRecords } from './pages/records.js';
import { render as renderEvidence } from './pages/evidence.js';
import { render as renderApproval } from './pages/approval.js';
import { render as renderAutoApproval } from './pages/autoapproval.js';
import { render as renderGroup } from './pages/group.js';
import { render as renderGroupSettings } from './pages/groupsettings.js';
import { render as renderMembers } from './pages/members.js';
import { render as renderRules } from './pages/rules.js';
import { render as renderLexicons } from './pages/lexicons.js';
import { render as renderTemplates } from './pages/templates.js';
import { render as renderLogs } from './pages/logs.js';
import { render as renderSystem } from './pages/system.js';
import { render as renderDocs } from './pages/docs.js';
import { render as renderSettingsSummary } from './pages/settings_summary.js';
import { render as renderDataFiles } from './pages/datafiles.js';

/* 路由表：页面 id → 页面模块的 render(v, ctx)；ctx 由 renderPage() 注入 */
const ROUTES = {
  overview: renderOverview,
  moderation: renderModeration,
  records: renderRecords,
  evidence: renderEvidence,
  approval: renderApproval,
  autoapproval: renderAutoApproval,
  group: renderGroup,
  groupsettings: renderGroupSettings,
  members: renderMembers,
  rules: renderRules,
  lexicons: renderLexicons,
  templates: renderTemplates,
  logs: renderLogs,
  system: renderSystem,
  docs: renderDocs,
  settings_summary: renderSettingsSummary,
  datafiles: renderDataFiles,
};

/* ---------- 主题 ---------- */
function applyTheme(theme, animate = false) {
  const next = theme === 'light' ? 'light' : 'dark';
  const root = document.documentElement;
  if (animate && S.theme && S.theme !== next) {
    // 切换期间给 html 挂过渡 class：让面板/文字/边框平滑淡变，280ms 后移除
    root.classList.add('theme-switching');
    clearTimeout(applyTheme._t);
    applyTheme._t = setTimeout(() => root.classList.remove('theme-switching'), 320);
  }
  S.theme = next;
  root.dataset.theme = S.theme;
  const btn = $('#themeBtn');
  if (btn) {
    btn.textContent = S.theme === 'dark' ? '☀' : '🌙';
    btn.title = S.theme === 'dark' ? '切换到浅色' : '切换到深色';
    btn.setAttribute('aria-pressed', S.theme === 'light' ? 'true' : 'false');
  }
}
async function initTheme(ctx) {
  // 主题优先级：插件保存的页面偏好 > AstrBot 宿主 isDark。bridge 不暴露“反向设置宿主主题”的接口。
  let saved = '';
  try { const r = await apiGet('ui_state'); saved = r.theme || ''; } catch (_) { /* 首次打开没有状态时忽略 */ }
  // 只有用户显式选择过（已保存页面偏好）才锁定主题，否则跟随宿主 onContext 的 isDark
  S.themeManual = !!saved;
  applyTheme(saved || (ctx && ctx.isDark === false ? 'light' : 'dark'));
}
async function toggleTheme() {
  const next = S.theme === 'dark' ? 'light' : 'dark';
  S.themeManual = true; // 用户手动切换后，宿主主题通知不再覆盖页面偏好
  applyTheme(next, true);
  try { await apiPost('ui_state/set', { theme: next }); } catch (e) { toast('外观已切换，但保存失败：' + e.message, true); }
}

/* ---------- 群 / 机器人选择器 ---------- */
async function loadGroups() {
  const r = await apiGet('groups');
  S.groups = r.groups || [];
  S.bots = [...new Set(S.groups.map(g => g.platform_id).filter(Boolean))];
  if (!S.botId && S.bots.length) S.botId = S.bots[0];
  if (!S.groupId || !S.groups.some(g => g.group_id === S.groupId)) {
    S.groupId = (S.groups.find(g => g.platform_id === S.botId) || S.groups[0] || {}).group_id || '';
  }
  renderSelectors();
}
function renderSelectors() {
  $('#botSel').innerHTML = S.bots.map(b => `<option value="${esc(b)}" ${b === S.botId ? 'selected' : ''}>${esc(b)}</option>`).join('') || '<option value="">无机器人</option>';
  const gs = S.groups.filter(g => !S.botId || g.platform_id === S.botId);
  $('#groupSel').innerHTML = gs.map(g => `<option value="${esc(g.group_id)}" ${g.group_id === S.groupId ? 'selected' : ''}>${esc(g.alias || g.remote_name || shortId(g.raw_group_id || g.group_id))}</option>`).join('') || '<option value="">无群记录</option>';
}

/* ---------- 未保存修改守卫（模板页 + 设置表单页共用三选一，不硬拦） ----------
 * 返回 true 表示可以继续切换；false 表示用户选择「留在当前」。 */
async function guardUnsaved(action) {
  if (S.page === 'templates' && TPL_STATE.dirty) {
    const choice = await tplDirtyChoice(action);
    if (choice === 'cancel') return false;
    if (choice === 'extra') return await tplSave();
    tplResetUnsaved();
    return true;
  }
  if (setHasUnsaved()) {
    const choice = await setDirtyChoice(action);
    if (choice === 'cancel') return false;
    if (choice === 'save') return await setSave();
    setResetUnsaved();
    return true;
  }
  return true;
}

/* ---------- 侧栏导航 ---------- */
// 导航作用域短标签：仅用于 title 悬浮说明，告诉用户“这个页签管哪一层”（不改导航视觉密度）
const SCOPE_NAV_LABEL = { global: '全局', group: '当前群', bot: '当前机器人', 'global+group': '全局默认 + 当前群覆盖' };
function renderNav() {
  const byId = Object.fromEntries(PAGES.map(p => [p[0], p]));
  const used = new Set();
  const item = ([id, name, ic]) => {
    used.add(id);
    const cfg = SCOPE_CFG[id] || { kind: 'global' };
    const tip = `${name} · 作用域：${SCOPE_NAV_LABEL[cfg.kind] || '全局'}`;
    const on = S.page === id;
    return `<button type="button" data-page="${id}" data-scope="${esc(cfg.kind)}" title="${esc(tip)}" class="${on ? 'active' : ''}"${on ? ' aria-current="page"' : ''}><span class="nav-ic" aria-hidden="true">${ic}</span>${name}</button>`;
  };
  let html = NAV_GROUPS.map(g => {
    const btns = g.ids.filter(id => byId[id]).map(id => item(byId[id])).join('');
    if (!btns) return '';
    return `<div class="nav-grp" aria-hidden="true">${esc(g.label)}</div>${btns}`;
  }).join('');
  // 兜底：PAGES 里新增但尚未归组的页面追加到末尾，避免漏掉入口
  const rest = PAGES.filter(p => !used.has(p[0])).map(item).join('');
  $('#nav').innerHTML = html + rest;
}

/* ---------- 页面路由 ---------- */
// 切页不关闭审计 SSE：实时流只能手动停止或整页卸载时关闭（见 pagehide/beforeunload 监听）
async function renderPage() {
  try { stopLogsAutoRefresh(); } catch (_) {}
  renderNav(); renderSelectors();
  const v = $('#view'); v.innerHTML = `<div class="empty">加载中…</div>`;
  // 先按本页作用域刷新顶栏（选择器显隐 + 作用域条），页面渲染完再挂页标题旁徽标
  applyScopeChrome();
  const fn = ROUTES[S.page] || ROUTES.overview;
  // ctx：页面间跳转与共享状态入口（页面模块不反向 import app.js，避免循环依赖）
  const ctx = { S, navigate, renderPage };
  try { await fn(v, ctx); } catch (e) { v.innerHTML = `<div class="panel"><h3>加载失败</h3><div class="muted">${esc(e.message)}</div><div class="row"><button class="btn" id="retryBtn" type="button">重试</button></div></div>`; $('#retryBtn')?.addEventListener('click', renderPage); }
  applyScopeChrome();
}
/* 页面内跳转入口（供 overview 等页面通过 ctx.navigate 调用） */
function navigate(page) {
  S.page = page;
  return renderPage();
}

async function boot() {
  try {
    S.ctx = await initBridge();
    $('#modeBadge').textContent = 'AstrBot Page';
    // 宿主切换亮/暗主题或语言时同步：未手动选择过主题就跟随宿主 isDark（CSS 变量随 html[data-theme] 自动适配，
    // 文档中心等纯 CSS 主题切换页面无需重建正文，避免丢失阅读位置）
    onContext((ctx) => {
      S.ctx = ctx;
      if (!S.themeManual && ctx && typeof ctx.isDark === 'boolean') applyTheme(ctx.isDark ? 'dark' : 'light');
    });
    await initTheme(S.ctx);
    await loadGroups();
    const st = await apiGet('status').catch(() => ({ version: '' }));
    try { if (st && st.timezone) setDisplayTimezone(st.timezone); } catch (_) {}
    $('#ver').textContent = st.version ? 'v' + st.version.replace('2.0.0-', '') : '';
    $('#boot').classList.add('hidden'); $('#app').classList.remove('hidden');
    renderNav(); renderSelectors(); await renderPage();
  } catch (e) {
    $('#boot-text').textContent = '初始化失败：' + e.message;
    toast(e.message, true);
  }
}

/* 事件委托：侧栏、作用域选择、刷新 */
$('#nav').addEventListener('click', async (e) => {
  const btn = e.target.closest('[data-page]'); if (!btn) return;
  if (btn.dataset.page === S.page) return;
  if (!await guardUnsaved('切换页面')) return;
  S.page = btn.dataset.page; renderPage();
});
$('#botSel').addEventListener('change', async (e) => {
  const prev = S.botId;
  if (S.page === 'templates' && TPL_STATE.dirty) {
    const choice = await tplDirtyChoice('切换机器人');
    if (choice === 'cancel') { e.target.value = prev; return; }
    if (choice === 'extra') {
      const okSaved = await tplSave();
      if (!okSaved) { e.target.value = prev; return; }
    } else {
      tplResetUnsaved();
    }
  }
  if (setHasUnsaved()) {           // 设置表单页未保存保护：保存/放弃/留在当前（保存按切换前的机器人写入）
    const choice = await setDirtyChoice('切换机器人');
    if (choice === 'cancel') { e.target.value = prev; return; }
    if (choice === 'save') { const okSaved = await setSave(); if (!okSaved) { e.target.value = prev; return; } }
    else setResetUnsaved();
  }
  S.botId = e.target.value; renderSelectors();
  const g = S.groups.find(x => x.platform_id === S.botId); if (g) S.groupId = g.group_id;
  renderSelectors(); renderPage();
});
$('#groupSel').addEventListener('change', async (e) => {
  const prev = S.groupId;
  if (S.page === 'templates' && TPL_STATE.dirty) {
    const choice = await tplDirtyChoice('切换群');
    if (choice === 'cancel') { e.target.value = prev; return; }
    if (choice === 'extra') {
      const okSaved = await tplSave();
      if (!okSaved) { e.target.value = prev; return; }
    } else {
      tplResetUnsaved();
    }
  }
  if (setHasUnsaved()) {           // 同上：保存按切换前的群写入，避免把 A 群修改写到 B 群
    const choice = await setDirtyChoice('切换群');
    if (choice === 'cancel') { e.target.value = prev; return; }
    if (choice === 'save') { const okSaved = await setSave(); if (!okSaved) { e.target.value = prev; return; } }
    else setResetUnsaved();
  }
  S.groupId = e.target.value; renderPage();
});
$('#themeBtn').addEventListener('click', toggleTheme);
$('#refreshBtn').addEventListener('click', async () => {
  // 刷新会重绘页面并丢弃未保存修改，先三选一确认
  if (!await guardUnsaved('刷新页面')) return;
  renderPage();
});
/* 整个插件页/浏览器关闭（页面级卸载）才关闭审计 SSE；侧栏切页不触发 */
function shutdownAuditLiveOnUnload() {
  const st = LOG_STATE.live;
  if (st.active || st.handle || st.reconnectTimer) stopAuditLive();
}
window.addEventListener('pagehide', shutdownAuditLiveOnUnload);
window.addEventListener('beforeunload', shutdownAuditLiveOnUnload);
boot();
