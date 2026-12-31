/* pages/records.js —— 记录与申诉页（当前群作用域，仅当前群生效）。
 * 职责：把本群的四类记录收进页内子页签（判定记录 / 处罚记录 / 申诉 / 待办），一次只加载当前子页签，不把整屏数据堆在一起。
 * 使用的真实接口（与 qgm2/interfaces/astrbot/web_handlers.py 字段一致，不猜字段）：
 *  - 判定：GET verdicts?group_id&limit（verdicts: id/ts/user_id/result/source/reason/action/severity/confidence/executed/dry_run/skipped_reason/matched/msg_id/reporter...）
 *          GET verdicts/detail?id（额外含 content_text/target_name/admin_note/prior_offenses/media/token 用量）
 *          GET verdicts/export?group_id&limit（走 bridge download 导出 JSON）、POST verdicts/clear{confirm,group_id}
 *          POST verdicts/prune{keep_days,max_records?}（后端按时间全库裁剪，确认文案已写明）
 *  - 处罚：GET penalties?group_id&status（penalties: id/action_type/status/verdict_id/user_id/reason/created_at/revoked_*）
 *          POST penalties/revoke{id,revoked_by,reason}（仅 active + mute 才显示撤销按钮）
 *  - 申诉：GET appeals?group_id&status、POST appeals/resolve{id,result:'accepted'|'rejected',resolved_by}
 *  - 待办：GET todo/list?group_id&limit（items+total）、POST todo/resolve{id,action,confirm:true}（action 仅 notice/recall/mute/recall_mute/dismiss）
 * 约定：所有写操作均页内 uiConfirm 二次确认、按钮 pending 防重复、成功 toast 并刷新当前子页签；
 *      加载态/空态/错误重试分别由 loadingBlock / table 空态 / errorBlock 承担；页面不反向 import app.js。
 * 契约：export async function render(v, ctx)。
 */
import { apiGet, apiPost, download } from '../api.js';
import {
  $, esc, fmtTime, shortId, table, toast, uiConfirm, noGroup,
  segTabs, loadingBlock, errorBlock, withPending,
  pill, severityPill, progressBar, jsonTree, chipBar, copyBtn,
} from '../ui.js';
import { S, REC_STATE } from '../state.js';
import { groupScopeText, scopeSection, scopeTag } from '../scope.js';

/* 子页签顺序即阅读顺序：先看判定、再看处罚与申诉、最后处理待办 */
const TABS = [
  { id: 'verdicts', label: '判定记录' },
  { id: 'penalties', label: '处罚记录' },
  { id: 'appeals', label: '申诉' },
  { id: 'todo', label: '待办' },
];

/* 待办动作：与后端 web_todo_resolve 允许的 action 集合完全一致（不虚构动作） */
const TODO_ACTIONS = [
  { id: 'notice', label: '仅提醒', cls: 'ghost' },
  { id: 'recall', label: '撤回', cls: 'ghost' },
  { id: 'mute', label: '禁言', cls: 'ghost' },
  { id: 'recall_mute', label: '撤回并禁言', cls: '' },
  { id: 'dismiss', label: '忽略', cls: 'ghost' },
];

/* 待办动作确认文案：以【动作名】开头与按钮文案一致，并写清会做什么 / 不会做什么，避免误操作 */
const TODO_CONFIRM = {
  notice: (id, who) => `【仅提醒】对成员 ${who} 发送提醒模板（msg_mod_warn）？\n只提醒：不撤回消息、不禁言。待办 #${id}`,
  recall: (id) => `【撤回】撤回待办 #${id} 对应的原消息？\n需要该记录带原始消息 ID（msg_id），否则后端会返回失败。`,
  mute: (id, who) => `【禁言】对待办 #${id} 的成员 ${who} 执行禁言？\n禁言时长按本群 mute_minutes（缺省 10 分钟），不会撤回消息。`,
  recall_mute: (id, who) => `【撤回并禁言】撤回待办 #${id} 的原消息并禁言成员 ${who}？\n禁言时长按本群 mute_minutes（缺省 10 分钟）。`,
  dismiss: (id) => `【忽略】忽略待办 #${id}？\n只标记 manual_dismiss，不再处罚、不撤回消息；该记录会离开待办列表。`,
};

/* 动作中文名（仅用于展示；后端字段 action_type 取值 mute / recall / kick） */
function actionLabel(t) {
  if (t === 'mute') return '禁言 mute';
  if (t === 'recall') return '撤回 recall';
  if (t === 'kick') return '踢出 kick';
  return String(t || '-');
}

/* 置信度 -> 百分比文案（0/空显示 '-'，与既有判定列表口径一致） */
function pct(c) {
  const n = Number(c);
  return Number.isFinite(n) && n > 0 ? Math.round(n * 100) + '%' : '-';
}

/* 判定状态：由真实字段 executed / dry_run / skipped_reason / action 推导（verdicts 表没有 status 列） */
function verdictState(r) {
  if (Number(r.dry_run)) return ['试运行', 'warn'];
  if (Number(r.executed)) return ['已执行', 'ok'];
  const sr = String(r.skipped_reason || '');
  if (sr === 'manual_dismiss' || r.action === 'dismissed') return ['已忽略', ''];
  if (sr) return ['已跳过', 'warn'];
  if (r.action === 'pending' || r.action === 'pending_review') return ['待人工复核', 'warn'];
  return ['仅记录', ''];
}

/* 判定结果徽标：result 字段实际取值 violation / normal（其它值原样展示，不伪装） */
function resultBadge(result) {
  const v = String(result || '');
  if (v === 'violation') return pill('违规 violation', 'err');
  if (v === 'normal') return pill('正常 normal', 'ok');
  return pill(v || '-', '');
}

/* 严重度单元格：色点 + 胶囊（颜色口径与 .sev-dot 一致） */
function sevCell(sev) {
  const key = String(sev || '').toLowerCase();
  if (!key) return '<span class="muted">-</span>';
  return `<span class="sev-cell"><span class="sev-dot ${esc(key)}" aria-hidden="true"></span>${severityPill(sev)}</span>`;
}

/* 置信度单元格：真实百分比 + 细比例条（无值显示 -，不补 0） */
function confCell(c) {
  const n = Number(c);
  if (!Number.isFinite(n) || n <= 0) return '<span class="muted">-</span>';
  const p = n <= 1 ? Math.round(n * 100) : Math.round(Math.min(100, n));
  return `<div class="cell-bar">${progressBar(p, 100, { tone: p >= 80 ? 'ok' : (p >= 50 ? 'warn' : 'err'), display: p + '%', ariaLabel: '置信度', thin: true })}</div>`;
}

/* 判定详情字段对：左侧字段名，右侧值（长值自动换行）；v 可为 HTML 片段由调用方指定 */
function kv(k, v) {
  const text = (v === null || v === undefined || v === '') ? '-' : String(v);
  return `<div class="kv"><span class="kv-k">${esc(k)}</span><span class="kv-v wrap-any">${esc(text)}</span></div>`;
}

/* 判定详情面板 HTML（字段全部来自 GET verdicts/detail 的真实返回）
 * 视觉：头部语义胶囊（状态 / 结果 / 严重度）→ 键值网格 → 原文段落 → 命中项 chips
 *      → 完整 JSON 用 jsonTree（语法高亮、默认展开 1 层、可复制），不再堆裸 JSON 文本。 */
function verdictDetailHtml(d) {
  const st = verdictState(d);
  const matched = Array.isArray(d.matched) ? d.matched : [];
  return `<div class="rec-detail-head">
      <b>判定详情 #${esc(d.id ?? '-')}</b>
      ${pill(st[0], st[1])}
      ${d.result ? resultBadge(d.result) : ''}
      ${d.severity ? severityPill(d.severity) : ''}
      <span class="muted small">${esc(fmtTime(d.ts))} · ${esc(d.member_name || d.target_name || d.user_id || '-')}</span>
      <span class="logs-head-space"></span>
      ${d.id ? copyBtn('#' + d.id, '复制 id', 'small ghost', '复制判定 id') : ''}
      <button class="btn small ghost" type="button" data-detail-close>关闭</button>
    </div>
    <div class="kv-grid">
      ${kv('结果', d.result)}${kv('来源', d.source)}${kv('严重度', d.severity)}${kv('动作', d.action)}
      ${kv('置信度', pct(d.confidence))}${kv('类别', [d.category_code, d.category_public].filter(Boolean).join(' / '))}
      ${kv('成员 openid', d.user_id)}${kv('消息 ID', d.msg_id)}${kv('举报人', d.reporter)}
      ${kv('已执行', Number(d.executed) ? '是' : '否')}${kv('试运行', Number(d.dry_run) ? '是' : '否')}${kv('跳过原因', d.skipped_reason)}
      ${kv('禁言秒数', d.ban_seconds)}${kv('历史违规次数', d.prior_offenses)}
      ${kv('Token（prompt / completion / total）', `${d.prompt_tokens ?? 0} / ${d.completion_tokens ?? 0} / ${d.total_tokens ?? 0}${d.cache_hit ? ' · 命中模型缓存（未调用模型）' : ''}`)}
    </div>
    ${d.reason ? `<div class="rec-detail-sec"><div class="rec-detail-k">原因</div><div class="wrap-any">${esc(d.reason)}</div></div>` : ''}
    ${d.content_text ? `<div class="rec-detail-sec"><div class="rec-detail-k">原始内容</div><blockquote class="quote">${esc(d.content_text)}</blockquote></div>` : ''}
    <div class="rec-detail-sec"><div class="rec-detail-k">命中项 matched（${matched.length}）</div>${matched.length
      ? `<div class="tpl-var-chips">${matched.map(m => `<span class="var-chip">${esc(m)}</span>`).join('')}</div>`
      : '<span class="muted small">无命中项</span>'}</div>
    ${d.admin_note ? `<div class="rec-detail-sec"><div class="rec-detail-k">管理员备注</div><div class="wrap-any">${esc(d.admin_note)}</div></div>` : ''}
    <div class="rec-detail-sec"><div class="rec-detail-k">完整 JSON（含 media 摘要）</div>${jsonTree(d, { title: 'verdicts/detail 返回', expand: 1, maxStr: 120 })}</div>`;
}

/* ---------- 子页签 1：判定记录 ---------- */
async function renderVerdicts(body, gid) {
  const limit = REC_STATE.verdictLimit;
  const r = await apiGet('verdicts', { group_id: gid, limit });
  const rows = r.verdicts || [];
  const nViol = rows.filter(x => String(x.result || '') === 'violation').length;
  const nNormal = rows.filter(x => String(x.result || '') === 'normal').length;
  const nDry = rows.filter(x => Number(x.dry_run)).length;
  body.innerHTML = `<div class="row rec-toolbar">
      <label class="scope-box" title="后端无分页参数：按 limit 取最近 N 条">显示条数
        <select data-rec-limit="verdicts">${[20, 50, 100, 200].map(n => `<option value="${n}" ${n === limit ? 'selected' : ''}>最近 ${n} 条</option>`).join('')}</select></label>
      <button class="btn small ghost" type="button" data-rec-refresh>刷新</button>
      <button class="btn small ghost" type="button" data-verdict-export>导出 JSON</button>
      <span class="muted small">verdicts?group_id&amp;limit：本次返回 ${rows.length} 条（无分页参数，不做前端假分页）</span>
    </div>
    <div class="rec-sum">
      ${pill(`本次加载 ${rows.length} 条`, 'info', { icon: '≡' })}
      ${pill(`违规 ${nViol}`, nViol ? 'err' : '')}
      ${pill(`正常 ${nNormal}`, 'ok')}
      ${pill(`试运行 ${nDry}`, nDry ? 'warn' : '')}
    </div>
    <div id="recDetail" class="rec-detail" hidden></div>
    ${table([
      { label: '时间', html: r => `<span class="rec-time">${esc(fmtTime(r.ts))}</span>` },
      { label: '成员', html: r => `${r.member_name ? `<b>${esc(r.member_name)}</b>` : `<span class="mono wrap-any">${esc(r.user_id || '-')}</span>`}${r.reporter ? `<br><span class="muted small">举报人 ${esc(r.reporter_name || r.reporter)}</span>` : ''}` },
      { label: '结果', html: r => resultBadge(r.result) },
      { label: '严重度', html: r => sevCell(r.severity) },
      { label: '动作', html: r => (r.action ? pill(r.action, 'violet', { icon: '➜' }) : '<span class="muted">-</span>') },
      { label: '状态', html: r => { const st = verdictState(r); return `${pill(st[0], st[1])}${r.skipped_reason ? `<br><span class="rec-mini wrap-any">${esc(r.skipped_reason)}</span>` : ''}`; } },
      { label: '置信度', html: r => confCell(r.confidence) },
      { label: '原因', html: r => `<span class="wrap-any" title="${esc(r.reason || '')}">${esc(r.reason || '-')}</span>` },
      { label: '操作', html: r => `<button class="btn small ghost" type="button" data-verdict-detail="${esc(r.id)}" aria-label="查看判定 #${esc(r.id)} 详情">详情</button>` },
    ], rows, '当前群暂无判定记录')}
    <details class="danger-zone">
      <summary>危险操作：清空 / 裁剪判定记录（均需二次确认）</summary>
      <div class="danger-body">
        <div class="row" style="margin:0">
          <button class="btn danger small" type="button" data-verdict-clear>清空本群判定记录</button>
          <span class="muted small">POST verdicts/clear：删除当前群全部判定记录，不可撤销，写审计日志</span>
        </div>
        <div class="row" style="margin:0">
          <label class="field" style="max-width:170px"><span>保留天数 keep_days</span><input id="recKeepDays" type="number" min="1" max="3650" step="1" value="30"></label>
          <label class="field" style="max-width:220px"><span>全库保留条数 max_records（可选）</span><input id="recMaxRecords" type="number" min="0" step="1" placeholder="留空则不按条数裁剪"></label>
          <button class="btn danger small" type="button" data-verdict-prune style="align-self:flex-end">按时间裁剪</button>
        </div>
        <p class="muted small">POST verdicts/prune：后端按 keep_days 删除<strong>全部群</strong>中更早的判定记录（不区分群）；填了 max_records 时额外只保留全库最新 N 条。</p>
      </div>
    </details>`;
  // 详情面板是刷新后重建的：若之前打开过某条判定详情，重新拉取填回
  if (REC_STATE.detailId) await fillVerdictDetail(body, REC_STATE.detailId);
}

/* 拉取并渲染判定详情（GET verdicts/detail?id=）：失败时在详情区给出重试按钮 */
async function fillVerdictDetail(body, id) {
  const box = $('#recDetail', body);
  if (!box) return;
  box.hidden = false;
  box.innerHTML = loadingBlock('判定详情加载中…');
  try {
    const r = await apiGet('verdicts/detail', { id });
    box.innerHTML = verdictDetailHtml(r.verdict || {});
  } catch (e) {
    box.innerHTML = errorBlock('判定详情加载失败：' + (e.message || ''), `data-verdict-detail="${esc(id)}"`);
  }
}

/* ---------- 子页签 2：处罚记录 ---------- */
/* 状态筛选芯片（写回隐藏的 data-rec-filter 原生 select 再派发 change，沿用既有筛选逻辑与载荷） */
const PEN_CHIPS = [{ id: '', label: '全部' }, { id: 'active', label: '生效中 active' }, { id: 'revoked', label: '已撤销 revoked' }];
const APPEAL_CHIPS = [{ id: 'pending', label: '待处理 pending' }, { id: 'resolved', label: '已处理 resolved' }, { id: '', label: '全部' }];

async function renderPenalties(body, gid) {
  const status = REC_STATE.penStatus;
  const r = await apiGet('penalties', { group_id: gid, status });
  const rows = r.penalties || [];
  const nActive = rows.filter(x => x.status === 'active').length;
  const nMute = rows.filter(x => x.action_type === 'mute').length;
  body.innerHTML = `<div class="row rec-toolbar">
      <div class="filter-row" data-rec-chip-for="penStatus">
        <span class="filter-k">状态</span>
        ${chipBar(PEN_CHIPS, status, 'data-rec-chip', { ariaLabel: '按状态筛选处罚记录' })}
        <select class="sr-only" data-rec-filter="penStatus" tabindex="-1" aria-hidden="true">${[['', '全部'], ['active', 'active（生效中）'], ['revoked', 'revoked（已撤销）']]
          .map(([v, l]) => `<option value="${v}" ${v === status ? 'selected' : ''}>${l}</option>`).join('')}</select>
      </div>
      <button class="btn small ghost" type="button" data-rec-refresh>刷新</button>
      <span class="muted small">penalties?group_id&amp;status：本次返回 ${rows.length} 条（后端上限 200 条，无分页参数）</span>
    </div>
    <div class="rec-sum">
      ${pill(`本次加载 ${rows.length} 条`, 'info', { icon: '≡' })}
      ${pill(`生效中 ${nActive}`, nActive ? 'warn' : '')}
      ${pill(`禁言类 ${nMute}`, nMute ? 'violet' : '')}
    </div>
    ${table([
      { label: 'ID', html: r => `<span class="mono">#${esc(r.id)}</span>` },
      { label: '类型', html: r => pill(actionLabel(r.action_type), r.action_type === 'mute' ? 'info' : 'violet') },
      { label: '状态', html: r => (r.status === 'active' ? pill('生效中 active', 'warn') : pill(r.status || '-', r.status === 'revoked' ? '' : '')) },
      { label: '成员', html: r => (r.member_name ? `<b>${esc(r.member_name)}</b>` : `<span class="mono wrap-any">${esc(r.user_id || '-')}</span>`) },
      { label: '关联判定', html: r => r.verdict_id ? `<button class="btn small ghost" type="button" data-verdict-detail="${esc(r.verdict_id)}">#${esc(r.verdict_id)}</button>` : '<span class="muted">-</span>' },
      { label: '原因', html: r => `<span class="wrap-any" title="${esc(r.reason || '')}">${esc(r.reason || '-')}</span>` },
      { label: '创建时间', html: r => `<span class="rec-time">${esc(fmtTime((r.created_at || 0) * 1000))}</span>` },
      { label: '撤销信息', html: r => r.status === 'revoked'
        ? `<span class="wrap-any">${esc(r.revoked_by || '-')} · ${esc(fmtTime((r.revoked_at || 0) * 1000))}${r.revoke_reason ? ' · ' + esc(r.revoke_reason) : ''}</span>`
        : '<span class="muted">-</span>' },
      { label: '操作', html: r => (r.status === 'active' && r.action_type === 'mute')
        ? `<button class="btn small danger" type="button" data-pen-revoke="${esc(r.id)}">撤销禁言</button>`
        : `<span class="muted small">${r.action_type === 'mute' ? '已非 active' : '仅禁言可撤销'}</span>` },
    ], rows, status ? `当前群暂无 ${esc(status)} 处罚记录` : '当前群暂无处罚记录')}
    <div id="recDetail" class="rec-detail" hidden></div>
    <p class="muted small">只有 status=active 的 mute 处罚可以撤销：POST penalties/revoke 会调用 QQ 接口解除禁言并把记录标记为 revoked；其他类型/状态后端不支持自动撤销，页面不提供按钮。</p>`;
  if (REC_STATE.detailId) await fillVerdictDetail(body, REC_STATE.detailId);
}

/* ---------- 子页签 3：申诉 ---------- */
async function renderAppeals(body, gid) {
  const status = REC_STATE.appealStatus;
  const r = await apiGet('appeals', { group_id: gid, status });
  const rows = r.appeals || [];
  const nPending = rows.filter(x => x.status === 'pending').length;
  const nAcc = rows.filter(x => x.result === 'accepted').length;
  const nRej = rows.filter(x => x.result === 'rejected').length;
  body.innerHTML = `<div class="row rec-toolbar">
      <div class="filter-row" data-rec-chip-for="appealStatus">
        <span class="filter-k">状态</span>
        ${chipBar(APPEAL_CHIPS, status, 'data-rec-chip', { ariaLabel: '按状态筛选申诉' })}
        <select class="sr-only" data-rec-filter="appealStatus" tabindex="-1" aria-hidden="true">${[['pending', '待处理 pending'], ['resolved', '已处理 resolved'], ['', '全部']]
          .map(([v, l]) => `<option value="${v}" ${v === status ? 'selected' : ''}>${l}</option>`).join('')}</select>
      </div>
      <button class="btn small ghost" type="button" data-rec-refresh>刷新</button>
      <span class="muted small">appeals?group_id&amp;status：本次返回 ${rows.length} 条（后端上限 200 条，无分页参数）</span>
    </div>
    <div class="rec-sum">
      ${pill(`本次加载 ${rows.length} 条`, 'info', { icon: '≡' })}
      ${pill(`待处理 ${nPending}`, nPending ? 'warn' : '')}
      ${pill(`通过 ${nAcc}`, nAcc ? 'ok' : '')}
      ${pill(`驳回 ${nRej}`, nRej ? 'err' : '')}
    </div>
    ${table([
      { label: 'ID', html: r => `<span class="mono">#${esc(r.id)}</span>` },
      { label: '关联判定', html: r => r.verdict_id ? `<button class="btn small ghost" type="button" data-verdict-detail="${esc(r.verdict_id)}">#${esc(r.verdict_id)}</button>` : '<span class="muted">-</span>' },
      { label: '申诉人', html: r => (r.member_name ? `<b>${esc(r.member_name)}</b>` : `<span class="mono wrap-any">${esc(r.user_id || '-')}</span>`) },
      { label: '申诉理由', html: r => `<span class="wrap-any" title="${esc(r.reason || '')}">${esc(r.reason || '-')}</span>` },
      { label: '状态', html: r => (r.status === 'pending' ? pill('待处理 pending', 'warn') : pill(r.status || '-', '')) },
      { label: '处理结果', html: r => r.result
        ? pill(r.result === 'accepted' ? '通过 accepted' : '驳回 rejected', r.result === 'accepted' ? 'ok' : 'err')
        : '<span class="muted">-</span>' },
      { label: '处理人', value: r => r.resolved_by || '-' },
      { label: '提交时间', html: r => `<span class="rec-time">${esc(fmtTime((r.created_at || 0) * 1000))}</span>` },
      { label: '更新时间', html: r => `<span class="rec-time">${esc(fmtTime((r.updated_at || 0) * 1000))}</span>` },
      { label: '操作', html: r => r.status === 'pending'
        ? `<div class="op-actions"><button class="btn small" type="button" data-appeal-resolve="accepted" data-id="${esc(r.id)}">通过</button><button class="btn small danger" type="button" data-appeal-resolve="rejected" data-id="${esc(r.id)}">驳回</button></div>`
        : '<span class="muted small">已处理</span>' },
    ], rows, status ? `当前群暂无 ${esc(status)} 申诉` : '当前群暂无申诉')}
    <div id="recDetail" class="rec-detail" hidden></div>
    <p class="muted small">通过（accepted）时后端会尝试自动撤销关联的禁言处罚（需要该群 QQ 凭据可用）；驳回（rejected）只更新申诉结果。处理人记为 web_admin。</p>`;
  if (REC_STATE.detailId) await fillVerdictDetail(body, REC_STATE.detailId);
}

/* ---------- 子页签 4：待办 ---------- */
async function renderTodo(body, gid) {
  const limit = REC_STATE.todoLimit;
  const r = await apiGet('todo/list', { group_id: gid, limit });
  const rows = r.items || [];
  const total = r.total ?? rows.length;
  body.innerHTML = `<div class="row rec-toolbar">
      <label class="scope-box" title="后端无分页参数：按 limit 取最近 N 条">显示条数
        <select data-rec-limit="todo">${[20, 50, 100, 200].map(n => `<option value="${n}" ${n === limit ? 'selected' : ''}>最近 ${n} 条</option>`).join('')}</select></label>
      <button class="btn small ghost" type="button" data-rec-refresh>刷新</button>
      <span class="muted small">todo/list?group_id&amp;limit：本次 ${rows.length} 条 / total ${esc(total)}</span>
    </div>
    <div class="rec-sum">
      ${pill(`本次 ${rows.length} 条`, 'info', { icon: '☑' })}
      ${pill(`待办总数 ${esc(total)}`, total > 0 ? 'warn' : 'ok')}
    </div>
    ${table([
      { label: '时间', html: r => `<span class="rec-time">${esc(fmtTime(r.ts))}</span>` },
      { label: '成员', html: r => (r.member_name || r.target_name) ? `<b>${esc(r.member_name || r.target_name)}</b>` : `<span class="muted small mono wrap-any">${esc(r.user_id || '-')}</span>` },
      { label: '原因', html: r => `<span class="wrap-any" title="${esc(r.reason || '')}">${esc(r.reason || '-')}</span>` },
      { label: '原内容', html: r => `<span class="wrap-any" title="${esc(r.content_text || '')}">${esc(r.content_text || '-')}</span>` },
      { label: '严重度', html: r => sevCell(r.severity) },
      { label: '置信度', html: r => confCell(r.confidence) },
      { label: '消息 ID', html: r => `<span class="mono">${esc(shortId(r.msg_id))}</span>` },
      { label: '处理', html: r => `<div class="op-actions">${TODO_ACTIONS.map(a =>
          `<button class="btn small ${a.cls}" type="button" data-todo-resolve="${a.id}" data-id="${esc(r.id)}" data-who="${esc(r.member_name || r.target_name || r.user_id || '该成员')}" data-uid="${esc(r.user_id || '')}">${a.label}</button>`).join('')}</div>` },
    ], rows, '当前群暂无待办（待人工复核的违规判定会出现在这里）')}
    <div id="recDetail" class="rec-detail" hidden></div>
    <p class="muted small">处理动作仅支持后端定义的 5 种：仅提醒 / 撤回 / 禁言 / 撤回并禁言 / 忽略；每次都会二次确认，载荷 {id, action, confirm:true}。禁言时长按本群 mute_minutes（缺省 10 分钟）；撤回需要记录带原始消息 ID。</p>`;
  if (REC_STATE.detailId) await fillVerdictDetail(body, REC_STATE.detailId);
}

/* 按当前子页签加载数据：加载态 / 错误重试都在本页内闭环（不落到 app.js 的整页错误） */
async function loadTab(body, gid) {
  const tab = REC_STATE.tab;
  body.innerHTML = loadingBlock();
  try {
    if (tab === 'penalties') await renderPenalties(body, gid);
    else if (tab === 'appeals') await renderAppeals(body, gid);
    else if (tab === 'todo') await renderTodo(body, gid);
    else await renderVerdicts(body, gid);
  } catch (e) {
    body.innerHTML = errorBlock(`${TABS.find(t => t.id === tab)?.label || '列表'}加载失败：${e.message || '请求失败'}`, `data-retry="${esc(tab)}"`);
  }
}

/* 子页签高亮同步（页签按钮在 body 之外，切页签只切换 class 不重建整页） */
function syncTabButtons(root, active) {
  root.querySelectorAll('[data-rec-tab]').forEach(b => {
    const on = b.dataset.recTab === active;
    b.classList.toggle('active', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
}

export async function render(v, ctx) {
  const gid = S.groupId;
  if (!gid) return noGroup(v, '记录与申诉', '仅当前群：判定记录 / 处罚记录 / 申诉 / 待办');
  // 切换群时回到默认子页签并收起详情，避免把上一个群的详情 id 带过来
  if (REC_STATE.groupId !== gid) {
    REC_STATE.groupId = gid; REC_STATE.tab = 'verdicts'; REC_STATE.detailId = 0;
  }
  const scopeText = groupScopeText();
  v.innerHTML = `<div class="page-title"><h2>记录与申诉</h2><p>仅当前群：判定记录 / 处罚记录 / 申诉 / 待办（按子页签按需加载，写操作均有二次确认）</p></div>
    ${scopeSection('group', '仅本群生效', `记录与申诉 · ${scopeText}`,
      '四类记录都按当前群过滤，随顶部「当前群」切换', `
      <div class="panel rec-panel">
        <div id="recShell">
          <div class="rec-head">
            ${segTabs(TABS, REC_STATE.tab, 'data-rec-tab')}
            <span class="muted small rec-hint">${scopeTag('group', '当前群')} ${esc(scopeText)}</span>
          </div>
          <div id="recBody">${loadingBlock()}</div>
        </div>
      </div>`)}`;
  // 子页签条与列表都包在每次 render 重建的 #recShell 内：
  // 监听挂在这层（随页面重建而失效），既覆盖页签点击又不会在常驻的 #view 上叠加监听
  const shell = $('#recShell', v);
  const body = $('#recBody', v);
  if (!shell || !body) return;

  /* 事件委托：body 随子页签重建，监听挂在稳定的 #recShell 上，避免重复绑定 */
  shell.addEventListener('click', async (e) => {
    const t = e.target.closest('[data-rec-tab],[data-rec-chip],[data-retry],[data-rec-refresh],[data-verdict-export],[data-verdict-clear],[data-verdict-prune],[data-verdict-detail],[data-detail-close],[data-pen-revoke],[data-appeal-resolve],[data-todo-resolve]');
    if (!t) return;

    /* —— 状态筛选芯片：写回同组隐藏 select 并派发 change，沿用既有筛选逻辑与载荷 —— */
    if (t.dataset.recChip !== undefined && !t.hasAttribute('data-rec-tab')) {
      const wrap = t.closest('[data-rec-chip-for]');
      const sel = wrap && wrap.querySelector('[data-rec-filter]');
      if (sel && sel.value !== t.dataset.recChip) {
        sel.value = t.dataset.recChip;
        sel.dispatchEvent(new Event('change', { bubbles: true }));
      }
      return;
    }

    /* —— 子页签切换 —— */
    if (t.dataset.recTab) {
      if (REC_STATE.tab === t.dataset.recTab) return;
      REC_STATE.tab = t.dataset.recTab; REC_STATE.detailId = 0;
      syncTabButtons(v, REC_STATE.tab);
      await loadTab(body, gid);
      return;
    }
    /* —— 错误重试 / 刷新当前子页 —— */
    if (t.hasAttribute('data-retry') || t.hasAttribute('data-rec-refresh')) { await loadTab(body, gid); return; }

    /* —— 判定详情：展开 / 收起 —— */
    if (t.hasAttribute('data-detail-close')) {
      REC_STATE.detailId = 0;
      const box = $('#recDetail', body);
      if (box) { box.hidden = true; box.innerHTML = ''; }
      return;
    }
    if (t.dataset.verdictDetail) {
      REC_STATE.detailId = Number(t.dataset.verdictDetail) || 0;
      await fillVerdictDetail(body, REC_STATE.detailId);
      return;
    }

    /* —— 导出判定记录（bridge download：相对路径 + query + 文件名） —— */
    if (t.hasAttribute('data-verdict-export')) {
      await withPending(t, async () => {
        try {
          const name = `verdicts-${String(gid).slice(-8)}-${new Date().toISOString().slice(0, 10)}.json`;
          await download('verdicts/export', { group_id: gid, limit: 200 }, name);
          toast('已开始下载导出文件（最近 200 条判定）');
        } catch (err) { toast(err.message || '导出失败', true); }
      }, '导出中…');
      return;
    }

    /* —— 清空本群判定记录：uiConfirm + {confirm:true, group_id} —— */
    if (t.hasAttribute('data-verdict-clear')) {
      const ok = await uiConfirm(`确认清空当前群「${scopeText}」的全部判定记录？\n不可撤销；只清空当前群判定，处罚 / 申诉 / 待办记录不受影响；会写入审计日志。`, '清空判定记录', '确认清空', '取消');
      if (!ok) return;
      await withPending(t, async () => {
        try {
          const r = await apiPost('verdicts/clear', { group_id: gid, confirm: true });
          toast(`已清空 ${r.cleared ?? 0} 条判定记录`);
          REC_STATE.detailId = 0;
          await loadTab(body, gid);
        } catch (err) { toast(err.message, true); }
      }, '清空中…');
      return;
    }

    /* —— 裁剪判定记录：uiConfirm + {keep_days, max_records?} —— */
    if (t.hasAttribute('data-verdict-prune')) {
      const keepRaw = ($('#recKeepDays', body)?.value ?? '').trim();
      const keep = Number(keepRaw);
      if (!keepRaw || !Number.isFinite(keep) || keep < 1 || keep > 3650) return toast('保留天数请填 1–3650 的整数', true);
      const maxRaw = ($('#recMaxRecords', body)?.value ?? '').trim();
      const payload = { keep_days: Math.round(keep) };
      if (maxRaw !== '') {
        const maxN = Number(maxRaw);
        if (!Number.isFinite(maxN) || maxN < 0) return toast('max_records 需为 ≥0 的整数，或留空', true);
        payload.max_records = Math.round(maxN);
      }
      const extra = payload.max_records !== undefined ? `，并只保留全库最新 ${payload.max_records} 条` : '';
      const ok = await uiConfirm(`按保留 ${payload.keep_days} 天裁剪判定记录？\n注意：后端 verdicts/prune 删除的是全部群中早于 ${payload.keep_days} 天的判定记录（不区分群）${extra}；不可撤销。`, '裁剪判定记录', '确认裁剪', '取消');
      if (!ok) return;
      await withPending(t, async () => {
        try {
          const r = await apiPost('verdicts/prune', payload);
          toast(`已裁剪 ${r.removed ?? 0} 条判定记录`);
          REC_STATE.detailId = 0;
          await loadTab(body, gid);
        } catch (err) { toast(err.message, true); }
      }, '裁剪中…');
      return;
    }

    /* —— 撤销禁言处罚（仅 active + mute 才有按钮）：uiConfirm + {id, revoked_by, reason} —— */
    if (t.dataset.penRevoke) {
      const id = Number(t.dataset.penRevoke) || 0;
      if (!id) return;
      const ok = await uiConfirm(`确认撤销处罚 #${id}？\n会调用 QQ 接口解除该成员禁言，并把处罚记录标记为 revoked（不可再次撤销）。`, '撤销禁言处罚', '确认撤销', '取消');
      if (!ok) return;
      await withPending(t, async () => {
        try {
          await apiPost('penalties/revoke', { id, revoked_by: 'web_admin', reason: 'webui 控制台手动撤销' });
          toast('禁言处罚已撤销');
          await loadTab(body, gid);
        } catch (err) { toast(err.message, true); }
      }, '撤销中…');
      return;
    }

    /* —— 处理申诉：uiConfirm + {id, result, resolved_by} —— */
    if (t.dataset.appealResolve) {
      const result = t.dataset.appealResolve;
      const id = Number(t.dataset.id) || 0;
      if (!id || (result !== 'accepted' && result !== 'rejected')) return;
      const accept = result === 'accepted';
      const ok = await uiConfirm(accept
        ? `确认通过申诉 #${id}？\n会把申诉标记 accepted，并尝试自动撤销关联的禁言处罚（需要该群 QQ 凭据可用）。`
        : `确认驳回申诉 #${id}？\n只把申诉标记 rejected，不做任何处罚变更。`, accept ? '通过申诉' : '驳回申诉', accept ? '确认通过' : '确认驳回', '取消');
      if (!ok) return;
      await withPending(t, async () => {
        try {
          await apiPost('appeals/resolve', { id, result, resolved_by: 'web_admin' });
          toast(accept ? '申诉已通过' : '申诉已驳回');
          await loadTab(body, gid);
        } catch (err) { toast(err.message, true); }
      }, '提交中…');
      return;
    }

    /* —— 处理待办：uiConfirm + {id, action, confirm:true} —— */
    if (t.dataset.todoResolve) {
      const action = t.dataset.todoResolve;
      const id = Number(t.dataset.id) || 0;
      const who = t.dataset.who || '该成员';
      if (!id || !TODO_CONFIRM[action]) return;
      const ok = await uiConfirm(TODO_CONFIRM[action](id, who), '处理待办', '确认处理', '取消');
      if (!ok) return;
      await withPending(t, async () => {
        try {
          const r = await apiPost('todo/resolve', { id, action, confirm: true });
          toast(r.message || '待办已处理');
          await loadTab(body, gid);
        } catch (err) { toast(err.message, true); }
      }, '处理中…');
    }
  });

  /* 条数 / 状态筛选变更：重新按新参数请求当前子页签 */
  shell.addEventListener('change', async (e) => {
    const sel = e.target.closest('[data-rec-limit],[data-rec-filter]');
    if (!sel) return;
    if (sel.dataset.recLimit === 'verdicts') REC_STATE.verdictLimit = Number(sel.value) || 50;
    else if (sel.dataset.recLimit === 'todo') REC_STATE.todoLimit = Number(sel.value) || 50;
    else if (sel.dataset.recFilter === 'penStatus') REC_STATE.penStatus = sel.value;
    else if (sel.dataset.recFilter === 'appealStatus') REC_STATE.appealStatus = sel.value;
    else return;
    await loadTab(body, gid);
  });

  await loadTab(body, gid);
}
