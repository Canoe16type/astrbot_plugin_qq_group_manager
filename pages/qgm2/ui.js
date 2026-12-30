/* ui.js —— 通用 UI 工具（零业务依赖，不发起任何请求，可被任意模块安全引用）。
 * 职责：DOM 查询 / 文本转义 / 时间与短 id 格式化 / toast / 页内模态弹窗（uiModal、uiConfirm、uiPrompt）
 *      / 通用 table 渲染 / 通用 trendChart 趋势图 / 无群占位块 noGroup；
 *      以及 pages/records.js、pages/evidence.js 复用的零业务小组件：
 *      badge（状态徽标）/ segTabs（页内子页签）/ loadingBlock / errorBlock（加载与错误重试）
 *      / preBlock（长文本与 JSON 安全换行）/ withPending（写操作按钮防重复）/ fmtBytes（字节体积）
 *      / kvGrid（键值信息网格）/ dangerFold（折叠危险操作区）。
 * 说明：插件页在 iframe 沙箱下原生 confirm/prompt 可能不可用，所有确认与输入必须走 uiConfirm/uiPrompt。
 */

/* 页面内弹窗元素查询（供各模块复用同一份选择器语义） */
export const $ = (sel, el = document) => el.querySelector(sel);

/* HTML 转义：所有拼进 innerHTML 的动态文本都要先过这里，避免注入破坏结构 */
export const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

/* 时间格式化：非法/空值退化为原文，避免出现 Invalid Date */
let DISPLAY_TZ = '';
export function setDisplayTimezone(tz) { DISPLAY_TZ = String(tz || ''); }
export const fmtTime = (t) => { if (!t) return '-'; const d = new Date(t); if (isNaN(d)) return String(t); try { return d.toLocaleString('zh-CN', {hour12:false, ...(DISPLAY_TZ ? {timeZone: DISPLAY_TZ} : {})}); } catch (_) { return d.toLocaleString('zh-CN', {hour12:false}); } };

/* 长 id 缩写：超过 12 位只保留末 8 位，避免撑破窄容器 */
export const shortId = (v) => String(v || '').length > 12 ? '…' + String(v).slice(-8) : String(v || '');

/* 顶部轻提示：2.8 秒后自动隐藏；bad=true 用错误配色 */
export function toast(msg, bad) {
  const el = $('#toast'); el.textContent = String(msg); el.className = 'toast' + (bad ? ' err' : '');
  clearTimeout(toast._t); toast._t = setTimeout(() => el.classList.add('hidden'), 2800);
}

/* 通用近 7 天趋势条：真实日统计（messages/verdicts/violations/penalties/active_groups），
 * 顶部给出 7 日合计 / 日均 / 峰值日 / 违规合计（全部由 rows 真实求和，不掺假数据）。
 * rows 为空时给出统一空态，不再留大片空白。 */
export function trendChart(rows) {
  const list = Array.isArray(rows) ? rows.slice(-7) : [];
  if (!list.length) return emptyState('暂无日统计', '有新消息产生后，这里才会累计每日流量与处置数据', '', '◌');
  const num = (r, k) => Number(r && r[k]) || 0;
  const max = Math.max(1, ...list.map(r => num(r, 'messages')));
  const total = list.reduce((n, r) => n + num(r, 'messages'), 0);
  const totalV = list.reduce((n, r) => n + num(r, 'verdicts'), 0);
  const totalViol = list.reduce((n, r) => n + num(r, 'violations'), 0);
  const totalPen = list.reduce((n, r) => n + num(r, 'penalties'), 0);
  const peak = list.reduce((a, r) => (num(r, 'messages') >= num(a, 'messages') ? r : a), list[0]);
  const sum = (v, k) => `<span class="tsum"><b>${esc(v)}</b><span>${esc(k)}</span></span>`;
  return `<div class="trend-sum" aria-label="近 7 天汇总">`
    + sum(total, '7 日消息合计') + sum(totalV, '判定合计') + sum(totalViol, '违规合计') + sum(totalPen, '处罚合计')
    + sum(String(peak && peak.date ? String(peak.date).slice(5) : '-'), `峰值日（${num(peak, 'messages')} 条）`)
    + '</div>'
    + `<div class="trend" role="img" aria-label="近 7 天群消息量柱状图">${list.map(r => {
      const v = num(r, 'messages'), h = Math.max(3, Math.round(v / max * 100));
      const tip = `${r.date}：消息 ${v} / 判定 ${num(r, 'verdicts')} / 违规 ${num(r, 'violations')} / 处罚 ${num(r, 'penalties')} / 活跃群 ${num(r, 'active_groups')}`;
      return `<div class="trend-col" title="${esc(tip)}"><div class="trend-val">${v}</div>`
        + `<div class="trend-bar-wrap"><div class="trend-bar" style="height:${h}%"></div></div>`
        + `<div class="trend-date">${esc(String(r.date || '').slice(5))}</div></div>`;
    }).join('')}</div>`;
}

/* 页面内弹窗：替代原生 confirm/prompt（Plugin Page iframe 沙箱下原生弹窗可能不显示）
 * 返回 Promise：确定=true / 取消=false / 第三个按钮='extra'；输入模式返回输入值或 null。
 * 键盘（Esc / Tab 焦点循环）在 document 捕获阶段处理，关闭后焦点回到触发元素。 */
export function uiModal({ title = '请确认', message = '', withInput = false, defaultValue = '', okText = '确定', cancelText = '取消', extraText = '', okClass = '' }) {
  return new Promise((resolve) => {
    const box = $('#uiModal'), input = $('#uiModalInput'), extra = $('#uiModalExtra'), ok = $('#uiModalOk');
    const prevFocus = document.activeElement;
    $('#uiModalTitle').textContent = title;
    $('#uiModalMsg').textContent = message;
    ok.textContent = okText;
    ok.className = 'btn ' + (okClass || '');
    $('#uiModalCancel').textContent = cancelText;
    extra.textContent = extraText || '保存并切换';
    extra.classList.toggle('hidden', !extraText);
    input.classList.toggle('hidden', !withInput);
    input.value = defaultValue || '';
    box.classList.remove('hidden');
    // 可聚焦元素（用于 Tab 焦点循环）：输入框（输入弹窗）/ 取消 / 确定 / 第三个按钮
    const focusables = () => [withInput ? input : null, $('#uiModalCancel'), ok, extraText ? extra : null]
      .filter(el => el && !el.disabled && !el.classList.contains('hidden') && el.offsetParent !== null);
    // 键盘一律在 document 捕获阶段处理：焦点在模态内或误落到背景都能响应 Esc / Tab
    const onKey = (e) => {
      if (box.classList.contains('hidden')) return;
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(false); return; }
      if (e.key !== 'Tab') return;
      const list = focusables();
      if (!list.length) { e.preventDefault(); box.focus(); return; }
      const i = list.indexOf(document.activeElement);
      if (e.shiftKey) { if (i <= 0) { e.preventDefault(); list[list.length - 1].focus(); } }
      else if (i === -1 || i === list.length - 1) { e.preventDefault(); list[0].focus(); }
    };
    document.addEventListener('keydown', onKey, true);
    const close = (result) => {
      document.removeEventListener('keydown', onKey, true);
      box.classList.add('hidden');
      box.onclick = null; ok.onclick = null; $('#uiModalCancel').onclick = null; extra.onclick = null; input.onkeydown = null;
      // 关闭后焦点回到打开前的触发元素
      if (prevFocus && prevFocus !== document.body && document.contains(prevFocus) && typeof prevFocus.focus === 'function') {
        try { prevFocus.focus(); } catch (_) { /* 触发元素已被重绘时忽略 */ }
      }
      if (withInput) resolve(result === true ? input.value : null);
      else if (extraText) resolve(result === true ? 'ok' : result === false ? 'cancel' : result);
      else resolve(result === true);
    };
    ok.onclick = () => close(true);
    $('#uiModalCancel').onclick = () => close(false);
    extra.onclick = () => close('extra');
    box.onclick = (e) => { if (e.target === box) close(false); };
    input.onkeydown = (e) => { if (e.key === 'Enter') close(true); };
    // 打开时把焦点收进对话框：输入弹窗聚焦输入框，其余聚焦对话框容器（#uiModal 带 tabindex="-1"）
    if (withInput) {
      input.focus();
      setTimeout(() => { if (!box.classList.contains('hidden')) input.focus(); }, 30);
    } else {
      box.focus();
    }
  });
}

/* 确认弹窗（替代 window.confirm） */
export function uiConfirm(message, title = '请确认', okText = '确定', cancelText = '取消') {
  return uiModal({ title, message, okText, cancelText });
}

/* 输入弹窗（替代 window.prompt）：取消返回 null */
export function uiPrompt(message, defaultValue = '', title = '请输入') {
  return uiModal({ title, message, withInput: true, defaultValue, okText: '确定' });
}

/* 通用表格：cols=[{label, key|value(r)|html(r)}]；空数据时渲染统一空态 */
export function table(cols, rows, empty = '暂无数据') {
  if (!rows || !rows.length) return `<div class="empty">${esc(empty)}</div>`;
  return `<table><thead><tr>${cols.map(c => `<th>${esc(c.label)}</th>`).join('')}</tr></thead><tbody>${
    rows.map(r => `<tr>${cols.map(c => `<td>${c.html ? c.html(r) : esc(c.value ? c.value(r) : r[c.key])}</td>`).join('')}</tr>`).join('')
  }</tbody></table>`;
}

/* 群作用域页面的统一占位：未选择当前群时提示先选群（moderation/members/rules 共用） */
export function noGroup(v, title, desc) {
  v.innerHTML = `<div class="page-title"><h2>${esc(title)}</h2><p>${esc(desc)}</p></div><div class="panel"><div class="empty">请先在上方选择当前群</div></div>`;
}

/* ---------- 数据页共用小组件（零业务依赖：records / evidence 共用） ---------- */

/* 统一状态徽标：tone = '' | 'ok' | 'warn' | 'err' | 'info'（与既有 .badge 配色一致） */
export function badge(text, tone = '') {
  return `<span class="badge${tone ? ' ' + esc(tone) : ''}">${esc(text)}</span>`;
}

/* 页内子页签：items=[{id,label,count?}]，active=当前 id；窄容器自动换行，不产生横向滚动 */
export function segTabs(items, active, attr = 'data-seg') {
  return `<div class="seg-tabs" role="tablist" aria-label="子页签">${items.map(it => {
    const on = it.id === active;
    const n = it.count === undefined || it.count === null ? '' : `<span class="seg-n">${esc(it.count)}</span>`;
    return `<button type="button" class="seg-tab${on ? ' active' : ''}" role="tab" aria-selected="${on ? 'true' : 'false'}" ${attr}="${esc(it.id)}">${esc(it.label)}${n}</button>`;
  }).join('')}</div>`;
}

/* 子页签/区块加载态（role=status 便于读屏播报） */
export function loadingBlock(text = '加载中…') {
  return `<div class="empty" role="status" aria-live="polite">${esc(text)}</div>`;
}

/* 子页签/区块错误态 + 重试按钮；retryAttr 传入完整 data 属性，例如 'data-retry="verdicts"' */
export function errorBlock(message, retryAttr = 'data-retry') {
  return `<div class="err-block" role="alert"><div class="err-msg">${esc(message || '加载失败')}</div><div class="row" style="margin:0"><button class="btn small ghost" type="button" ${retryAttr}>重试</button></div></div>`;
}

/* 长文本 / JSON 安全展示：字符串原样、对象格式化；强制换行避免撑破窄容器 */
export function preBlock(value, emptyText = '（空）') {
  let text = '';
  if (value === null || value === undefined || value === '') text = '';
  else if (typeof value === 'string') text = value;
  else { try { text = JSON.stringify(value, null, 2); } catch (_) { text = String(value); } }
  if (!text) return `<div class="muted small">${esc(emptyText)}</div>`;
  return `<pre class="mono wrap-any">${esc(text)}</pre>`;
}

/* 写操作按钮防重复：禁用 + 文案改“处理中…”，结束后（节点仍在 DOM 时）恢复；不吞异常，由回调自行 toast */
export async function withPending(btn, fn, pendingText = '处理中…') {
  if (btn && btn.disabled) return undefined;
  const oldText = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = pendingText; }
  try { return await fn(); }
  finally { if (btn && document.contains(btn)) { btn.disabled = false; btn.textContent = oldText; } }
}

/* 字节体积格式化（证据列表等共用）：1024 进制，保留 1 位小数 */
export function fmtBytes(n) {
  const v = Number(n) || 0;
  if (v < 1024) return v + ' B';
  if (v < 1024 * 1024) return (v / 1024).toFixed(1) + ' KB';
  return (v / 1024 / 1024).toFixed(1) + ' MB';
}

/* 键值信息网格（自动审批策略卡片 / 群管理基础信息共用）：
 * pairs = [{ k: 字段名, v: 文本 | html: 可信 HTML 片段, mono?: 等宽, wrap?: 强制换行 }]
 * 空值（null/undefined/''）统一显示 —；纯文本一律 esc 后再落 DOM。 */
export function kvGrid(pairs) {
  return `<div class="kv-grid">${(pairs || []).map(p => {
    const empty = p.v === null || p.v === undefined || p.v === '';
    const val = p.html !== undefined ? p.html : (empty ? '—' : esc(p.v));
    const cls = 'kv-v' + (p.mono ? ' mono' : '') + (p.wrap ? ' wrap-any' : '');
    const rowCls = 'kv' + (p.wide ? ' kv-wide' : '') + (p.tone ? ' tone-' + esc(p.tone) : '');
    const k = p.icon ? `<span class="kv-ic" aria-hidden="true">${esc(p.icon)}</span>${esc(p.k)}` : esc(p.k);
    return `<div class="${rowCls}"><div class="kv-k">${k}</div><div class="${cls}">${val}</div></div>`;
  }).join('')}</div>`;
}

/* 折叠的危险操作区（自动审批删除策略 / 群管理清理本群数据共用）：
 * 复用既有 .danger-zone 折叠样式，默认收起，避免误触；bodyHtml 由页面自己拼（含按钮与影响说明）。 */
export function dangerFold(summary, bodyHtml, open = false) {
  return `<details class="danger-zone"${open ? ' open' : ''}><summary>${esc(summary)}</summary><div class="danger-body">${bodyHtml}</div></details>`;
}

/* =====================================================================================
 * 视觉升级小组件（零依赖 · 零请求 · 可被任意页面按需引用）
 *  - pill：状态 / 级别 / 严重度语义胶囊（色点 + 图标 + 文字）
 *  - statCard：指标卡（可选真实比例的进度条）
 *  - progressBar：比例条 / 进度条（只吃真实 value/max，不造假）
 *  - chipBar：过滤芯片 / 分段控件（可回写既有 <select> 兼容旧逻辑）
 *  - emptyState / errorState / skeletonBlock：空态 / 错误态 / 加载骨架
 *  - jsonTree：可折叠 JSON 树（语法高亮 + 复制 + 默认展开 2 层 + 懒展开 + 长串截断）
 *  - copyBtn：一键复制（Clipboard API，失败降级 textarea + execCommand，不依赖 localStorage）
 * 说明：所有动态文本一律 esc 后再落 DOM；事件统一在 document 上委托一次，不随页面重建叠加监听。
 * ===================================================================================== */

/* 语义色点默认图标：色点本身已表达语义，这里只给可读的辅助符号 */
const PILL_ICON = { ok: '✔', warn: '!', err: '✕', info: 'i', violet: '◈' };

/* 语义胶囊：tone = '' | 'ok' | 'warn' | 'err' | 'info' | 'violet'（与 .badge 同一套配色语义）
 * icon 可传自定义字符（如功能模块图标），不传时按 tone 取默认符号；dot=false 可去掉色点。 */
export function pill(text, tone = '', opts = {}) {
  const t = String(tone || '');
  const icon = opts.icon !== undefined ? opts.icon : (PILL_ICON[t] || '');
  const dot = opts.dot === false ? '' : '<span class="pdot" aria-hidden="true"></span>';
  const cls = 'pill' + (t ? ' ' + esc(t) : '') + (opts.cls ? ' ' + esc(opts.cls) : '');
  const title = opts.title ? ` title="${esc(opts.title)}"` : '';
  return `<span class="${cls}"${title}>${dot}${icon ? `<span class="pic" aria-hidden="true">${esc(icon)}</span>` : ''}<span class="pt">${esc(text)}</span></span>`;
}

/* 语义映射（供列表/日志/记录统一颜色口径，避免每页各写一套） */
export const SEV_TONE = { critical: 'err', high: 'err', medium: 'warn', normal: 'info', low: 'ok' };
export function severityPill(sev) {
  const key = String(sev || '').toLowerCase();
  const cn = { critical: '严重', high: '高', medium: '中', normal: '普通', low: '低' };
  if (!key) return pill('未分级', '');
  return pill(cn[key] || String(sev), SEV_TONE[key] || '', { title: `严重度：${sev}` });
}
export function levelTone(level) {
  const up = String(level || '').toUpperCase();
  if (up === 'ERROR' || up === 'CRITICAL' || up === 'CRIT' || up === '错误' || up === '严重') return 'err';
  if (up === 'WARN' || up === 'WARNING' || up === '警告') return 'warn';
  if (up === 'DEBUG' || up === '调试') return '';
  return 'info';
}
export function resultTone(result) {
  const v = String(result || '').toLowerCase();
  if (v === 'violation' || v === 'rejected' || v === '失败' || v === 'failed') return 'err';
  if (v === 'normal' || v === 'accepted' || v === '成功' || v === 'ok' || v === '已通过') return 'ok';
  if (v === 'pending' || v === 'warn' || v === '警告' || v === '已跳过' || v === '试运行') return 'warn';
  return '';
}

/* 指标卡：k 标题 / v 主数值 / sub 副说明 / icon 图标 / tone 语义 / bar 真实比例 {value,max,tone,display} */
export function statCard({ k = '', v = '', sub = '', icon = '', tone = '', bar = null, id = '' } = {}) {
  const barHtml = bar ? progressBar(bar.value, bar.max, { tone: bar.tone || tone, display: bar.display, label: '', thin: true }) : '';
  return `<div class="card card-metric${tone ? ' tone-' + esc(tone) : ''}">`
    + `<div class="k">${icon ? `<span class="cm-ic" aria-hidden="true">${esc(icon)}</span>` : ''}${esc(k)}</div>`
    + `<div class="v"${id ? ` id="${esc(id)}"` : ''}>${esc(v ?? 0)}</div>`
    + (sub ? `<div class="s">${esc(sub)}</div>` : '')
    + barHtml
    + '</div>';
}

/* 比例条 / 进度条：只接受真实数值，max<=0 时渲染空条并显示 —（不编造百分比）
 * opts: { label, display, tone, thin, title } */
export function progressBar(value, max, opts = {}) {
  const v = Number(value), m = Number(max);
  const valid = Number.isFinite(v) && Number.isFinite(m) && m > 0;
  const ratio = valid ? Math.max(0, Math.min(1, v / m)) : 0;
  const pct = Math.round(ratio * 100);
  const tone = opts.tone ? ' ' + esc(opts.tone) : '';
  const display = opts.display !== undefined ? opts.display : (valid ? pct + '%' : '—');
  const label = opts.label ? `<span class="pbar-l">${esc(opts.label)}</span>` : '';
  const title = opts.title || (opts.label ? `${opts.label} ${display}` : display);
  return `<div class="pbar-wrap${opts.thin ? ' is-thin' : ''}" title="${esc(title)}">`
    + ((label || display) ? `<div class="pbar-head">${label}<span class="pbar-v">${esc(display)}</span></div>` : '')
    + `<div class="pbar${tone}" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${valid ? pct : 0}"`
    + ` aria-label="${esc(opts.ariaLabel || opts.label || title)}"><span style="width:${valid ? pct : 0}%"></span></div></div>`;
}

/* 过滤芯片 / 分段控件：items=[{id,label,count?}]，active=当前值
 * attr 用于写回逻辑（如 'data-copy' 系列由页面自己委托）；selectFor 传入既有 <select> 的 data 属性值时，
 * 芯片只负责把值写回同容器内的隐藏 <select> 并派发 change，既有委托逻辑与载荷完全不变。 */
export function chipBar(items, active, attr = 'data-chip', opts = {}) {
  const label = opts.ariaLabel ? ` role="group" aria-label="${esc(opts.ariaLabel)}"` : '';
  return `<div class="chip-bar"${label}>${(items || []).map(it => {
    const on = String(it.id) === String(active);
    const n = it.count === undefined || it.count === null ? '' : `<span class="fchip-n">${esc(it.count)}</span>`;
    return `<button type="button" class="fchip${on ? ' active' : ''}" ${attr}="${esc(it.id)}"`
      + (it.title ? ` title="${esc(it.title)}"` : '') + ` aria-pressed="${on ? 'true' : 'false'}">${esc(it.label)}${n}</button>`;
  }).join('')}</div>`;
}

/* 空态 / 错误态提示组件：图标 + 一句人话 + 主操作按钮（actionHtml 由页面拼，可含多个按钮）
 * kind: 'empty'（默认）| 'error'（错误态，红色描边 + role=alert） */
export function stateBlock({ kind = 'empty', icon = '', title = '', desc = '', actionHtml = '', tone = '' } = {}) {
  const isErr = kind === 'error';
  const ic = icon || (isErr ? '⚠' : '◌');
  const role = isErr ? ' role="alert"' : '';
  const cls = 'state-block' + (isErr ? ' is-err' : '') + (tone ? ' tone-' + esc(tone) : '');
  return `<div class="${cls}"${role}>`
    + `<div class="state-ic" aria-hidden="true">${esc(ic)}</div>`
    + (title ? `<div class="state-t">${esc(title)}</div>` : '')
    + (desc ? `<div class="state-d">${esc(desc)}</div>` : '')
    + (actionHtml ? `<div class="state-a">${actionHtml}</div>` : '')
    + '</div>';
}
/* 空态（快捷写法） */
export function emptyState(title, desc = '', actionHtml = '', icon = '') {
  return stateBlock({ kind: 'empty', icon, title, desc, actionHtml });
}
/* 错误态（图标 + 人话 + 重试主按钮）；retryAttr 透传页面既有重试选择器，保持事件逻辑不变 */
export function errorState(message, retryAttr = 'data-retry', retryText = '重试') {
  return stateBlock({
    kind: 'error', icon: '⚠', title: '加载失败', desc: message || '请求失败，请稍后重试',
    actionHtml: `<button class="btn small" type="button" ${retryAttr}>${esc(retryText)}</button>`,
  });
}

/* 加载骨架（低开销：纯 CSS 微光，单帧 12 行以内；rows 为骨架条数量） */
export function skeletonBlock(rows = 4, cls = '') {
  const n = Math.max(1, Math.min(12, Number(rows) || 4));
  return `<div class="log-skel${cls ? ' ' + esc(cls) : ''}" aria-hidden="true">${'<span></span>'.repeat(n)}</div>`;
}

/* ---------- 一键复制（Clipboard API + 降级；不依赖 localStorage） ---------- */
async function copyText(text) {
  const s = String(text ?? '');
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      await navigator.clipboard.writeText(s);
      return true;
    }
  } catch (_) { /* 权限被拒 / 非安全上下文：走下面的降级路径 */ }
  try {
    if (typeof document === 'undefined') return false;
    const ta = document.createElement('textarea');
    ta.value = s;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed'; ta.style.top = '-1000px'; ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    if (ta.setSelectionRange) ta.setSelectionRange(0, ta.value.length);
    const ok = typeof document.execCommand === 'function' && document.execCommand('copy');
    document.body.removeChild(ta);
    return !!ok;
  } catch (_) { return false; }
}
async function doCopy(text, btn) {
  const ok = await copyText(text);
  if (!ok) { toast('复制失败：当前环境不允许访问剪贴板，请手动选择文本复制', true); return; }
  if (btn && document.contains(btn)) {
    const old = btn.dataset.copyLabel || btn.textContent;
    if (!btn.dataset.copyLabel) btn.dataset.copyLabel = old;
    btn.textContent = '已复制 ✓';
    btn.classList.add('is-copied');
    clearTimeout(btn._copyT);
    btn._copyT = setTimeout(() => {
      if (document.contains(btn)) { btn.textContent = btn.dataset.copyLabel || old; btn.classList.remove('is-copied'); }
    }, 1400);
  }
  toast('已复制到剪贴板');
}

/* 一键复制按钮：文本经 encodeURIComponent 放进 data-copy，避免引号/换行破坏属性 */
export function copyBtn(text, label = '复制', cls = 'small ghost', ariaLabel = '') {
  const enc = encodeURIComponent(String(text ?? ''));
  return `<button type="button" class="btn ${esc(cls)} copy-btn" data-copy="${esc(enc)}" aria-label="${esc(ariaLabel || label)}">⧉ ${esc(label)}</button>`;
}

/* ---------- 可折叠 JSON 树 ---------- */
const JT_REG = new Map();      // 根节点 id → 原始值（只保留最近若干棵，避免无限增长）
let JT_SEQ = 0;
function jtRegister(v) {
  const id = 'jt' + (++JT_SEQ);
  JT_REG.set(id, v);
  if (JT_REG.size > 60) { const first = JT_REG.keys().next().value; JT_REG.delete(first); }
  return id;
}
function jtType(v) {
  if (v === null || v === undefined) return 'null';
  if (Array.isArray(v)) return 'array';
  const t = typeof v;
  if (t === 'object') return 'object';
  if (t === 'number') return 'number';
  if (t === 'boolean') return 'boolean';
  if (t === 'string') return 'string';
  return 'other';
}
function jtEntries(v) {
  if (Array.isArray(v)) return v.map((x, i) => [String(i), x]);
  return Object.keys(v || {}).map(k => [k, v[k]]);
}
function jtPrimHtml(v, o) {
  const t = jtType(v);
  if (t === 'null') return '<span class="jt-null">null</span>';
  if (t === 'boolean') return `<span class="jt-bool">${v ? 'true' : 'false'}</span>`;
  if (t === 'number') return `<span class="jt-num">${esc(String(v))}</span>`;
  const s = v === undefined ? '' : String(v);
  if (s.length <= o.maxStr) return `<span class="jt-str">"${esc(s)}"</span>`;
  return `<span class="jt-str jt-ell">"${esc(s.slice(0, o.maxStr))}…"</span>`
    + `<span class="jt-str jt-full hidden">"${esc(s)}"</span>`
    + `<button type="button" class="jt-more" data-jt-more aria-expanded="false">展开全文（${s.length} 字符）</button>`;
}
function jtKidsHtml(entries, path, depth, o) {
  const shown = entries.slice(0, o.maxItems);
  const rest = entries.length - shown.length;
  let html = shown.map(([k, v]) => jtNodeHtml(v, k, path.concat([k]), depth, o)).join('');
  if (rest > 0) html += `<li class="jt-leaf jt-rest">… 另有 ${rest} 项未展开渲染（共 ${entries.length} 项，可点右上角复制完整 JSON）</li>`;
  return html;
}
function jtNodeHtml(val, keyLabel, path, depth, o) {
  const t = jtType(val);
  const keyHtml = keyLabel === null || keyLabel === undefined ? ''
    : `<span class="jt-key">${esc(keyLabel)}</span><span class="jt-colon">:</span>`;
  if (t !== 'object' && t !== 'array') return `<li class="jt-leaf">${keyHtml}${jtPrimHtml(val, o)}</li>`;
  const entries = jtEntries(val);
  const n = entries.length;
  const openBr = t === 'array' ? '[' : '{', closeBr = t === 'array' ? ']' : '}';
  const open = depth < o.expand;
  const lazy = !open && n > 0;
  const kids = n === 0 ? '' : (lazy ? '' : jtKidsHtml(entries, path, depth + 1, o));
  return `<li class="jt-branch${n ? '' : ' is-empty'}"><details class="jt-node" data-jt-path="${esc(JSON.stringify(path))}"${open ? ' open' : ''}>`
    + `<summary class="jt-sum" title="${esc(`${openBr} ${n} 项 ${closeBr}`)}">`
    + `<span class="jt-caret" aria-hidden="true">▸</span>${keyHtml}`
    + `<span class="jt-brace">${openBr}</span><span class="jt-meta">${n ? n + ' 项' : '空'}</span><span class="jt-brace">${closeBr}</span>`
    + '</summary>'
    + (n ? `<ul class="jt-kids"${lazy ? ' data-jt-lazy="1"' : ''}>${kids}</ul>` : '')
    + '</details></li>';
}
function jtOpts(rootEl) {
  const d = (rootEl && rootEl.dataset) || {};
  return {
    expand: Math.max(0, Number(d.jtExpand) || 0),
    maxStr: Math.max(20, Number(d.jtMaxStr) || 140),
    maxItems: Math.max(10, Number(d.jtMaxItems) || 60),
  };
}
function jtRootValue(rootEl) {
  if (!rootEl) return undefined;
  return JT_REG.get(rootEl.dataset.jtRoot);
}
function jtResolve(rootEl, pathJson) {
  let cur = jtRootValue(rootEl);
  let path = [];
  try { path = JSON.parse(pathJson || '[]'); } catch (_) { path = []; }
  for (const seg of path) {
    if (cur === null || cur === undefined) return undefined;
    cur = cur[seg];
  }
  return cur;
}
function jtBuildChildren(details) {
  if (!details) return;
  const ul = details.querySelector(':scope > ul.jt-kids');
  if (!ul || ul.dataset.jtLazy !== '1') return;
  const rootEl = details.closest('[data-jt-root]');
  const val = jtResolve(rootEl, details.dataset.jtPath);
  if (val === null || typeof val !== 'object') { delete ul.dataset.jtLazy; return; }
  let path = [];
  try { path = JSON.parse(details.dataset.jtPath || '[]'); } catch (_) { path = []; }
  ul.innerHTML = jtKidsHtml(jtEntries(val), path, path.length + 1, jtOpts(rootEl));
  delete ul.dataset.jtLazy;
}

/* 可折叠 JSON 树：value 为任意 JSON 值；opts = { title, expand=2, maxStr=140, maxItems=60 }
 * - 语法高亮 key / string / number / boolean / null；
 * - 默认展开 2 层，更深层的容器在首次展开时才生成子节点（大对象不卡顿）；
 * - 长字符串默认截断，可点「展开全文」；右上角复制按钮复制完整 JSON；
 * - 所有文本先 esc，复制失败有 toast 降级提示，不依赖 localStorage。 */
export function jsonTree(value, opts = {}) {
  const o = {
    expand: opts.expand === undefined ? 2 : Math.max(0, Number(opts.expand) || 0),
    maxStr: Math.max(20, Number(opts.maxStr) || 140),
    maxItems: Math.max(10, Number(opts.maxItems) || 60),
  };
  const id = jtRegister(value);
  const title = opts.title ? `<span class="jt-title">${esc(opts.title)}</span>` : '<span class="jt-title">JSON</span>';
  const body = `<ul class="jt-tree">${jtNodeHtml(value, null, [], 0, o)}</ul>`;
  // opts.copy === false 时不渲染复制按钮（只读展示场景），默认渲染
  const copyHtml = opts.copy === false ? ''
    : '<button type="button" class="btn small ghost copy-btn jt-copy" data-jt-copy aria-label="复制完整 JSON">⧉ 复制 JSON</button>';
  return `<div class="jt" data-jt-root="${esc(id)}" data-jt-expand="${o.expand}" data-jt-max-str="${o.maxStr}" data-jt-max-items="${o.maxItems}">`
    + `<div class="jt-head">${title}<span class="jt-hint">点 ▸ 展开 / 收起</span>`
    + copyHtml + '</div>'
    + body + '</div>';
}

/* 原始信息块：像 JSON 的字符串用 jsonTree 渲染，其余（普通文本/空）退回可折叠 pre。
 * 用于日志「原始信息」、判定详情等需要保留原文但不想堆纯文本的位置。 */
export function rawBlock(value, title = '原始信息') {
  const s = typeof value === 'string' ? value : (() => { try { return JSON.stringify(value, null, 2); } catch (_) { return String(value ?? ''); } })();
  const text = String(s || '').trim();
  if (!text) return '<div class="muted small">（无原始信息）</div>';
  const looksJson = (text.startsWith('{') && text.endsWith('}')) || (text.startsWith('[') && text.endsWith(']'));
  if (looksJson) {
    try { return jsonTree(JSON.parse(text), { title, expand: 1 }); } catch (_) { /* 不是合法 JSON：按原文展示 */ }
  }
  return `<div class="raw-text mono wrap-any">${esc(text)}</div>`;
}

/* ---------- 全局事件委托（只注册一次：复制 / JSON 树展开 / 长字符串展开） ---------- */
if (typeof document !== 'undefined' && !document.__qgmUiDelegated) {
  document.__qgmUiDelegated = true;
  document.addEventListener('click', (e) => {
    const t = e.target;
    if (!t || typeof t.closest !== 'function') return;
    /* JSON 树节点展开/收起：手动接管，展开到懒加载节点时才生成子节点 */
    const sum = t.closest('.jt-sum');
    if (sum) {
      const d = sum.parentElement;
      if (d && d.tagName === 'DETAILS') {
        e.preventDefault();
        d.open = !d.open;
        if (d.open) jtBuildChildren(d);
      }
      return;
    }
    const more = t.closest('[data-jt-more]');
    if (more) {
      e.preventDefault();
      const leaf = more.closest('.jt-leaf');
      if (leaf) {
        const ell = leaf.querySelector('.jt-ell'), full = leaf.querySelector('.jt-full');
        const showFull = !!full && full.classList.contains('hidden');
        if (!more.dataset.jtLabel) more.dataset.jtLabel = more.textContent;
        if (ell && full) { ell.classList.toggle('hidden', showFull); full.classList.toggle('hidden', !showFull); }
        more.textContent = showFull ? '收起全文' : (more.dataset.jtLabel || '展开全文');
        more.setAttribute('aria-expanded', showFull ? 'true' : 'false');
      }
      return;
    }
    const jtCopy = t.closest('[data-jt-copy]');
    if (jtCopy) {
      e.preventDefault();
      const rootEl = jtCopy.closest('[data-jt-root]');
      const val = jtRootValue(rootEl);
      let text = '';
      try { text = JSON.stringify(val, null, 2); } catch (_) { text = String(val ?? ''); }
      doCopy(text === undefined ? 'null' : text, jtCopy);
      return;
    }
    const copyEl = t.closest('[data-copy]');
    if (copyEl) {
      e.preventDefault();
      let text = '';
      try { text = decodeURIComponent(copyEl.dataset.copy || ''); } catch (_) { text = copyEl.dataset.copy || ''; }
      doCopy(text, copyEl);
      return;
    }
  });
}

/* ---------- 设置总览页共用：设置值摘要（零业务依赖，只做展示格式化） ---------- */

/* 设置值短文本：bool → 是/否；空值 → （空）；数组 → 逗号分隔（供只读汇总与提示复用） */
export function valText(v) {
  if (v === true) return '是';
  if (v === false) return '否';
  if (v === null || v === undefined || v === '') return '（空）';
  if (Array.isArray(v)) return v.length ? v.map(x => String(x)).join(', ') : '（空列表）';
  if (typeof v === 'object') { try { return JSON.stringify(v); } catch (_) { return String(v); } }
  return String(v);
}

/* 设置值 tag 列表（数组型设置）：最多展示 max 个 chip，其余折叠为 “+n” 提示；空数组给出人话占位 */
export function valChips(list, max = 8, emptyText = '（空列表）') {
  const arr = Array.isArray(list) ? list : [];
  if (!arr.length) return `<span class="muted small">${esc(emptyText)}</span>`;
  const n = Math.max(1, Number(max) || 8);
  const head = arr.slice(0, n).map(x => `<span class="ss-chip mono">${esc(String(x))}</span>`).join('');
  const rest = arr.length > n ? `<span class="muted small">+${arr.length - n}</span>` : '';
  return `<span class="ss-chips">${head}${rest}</span>`;
}
