/* pages/autoapproval.js —— 自动审批页（当前机器人 / platform_id 作用域）。
 * 职责：QQ 自动审批策略的完整管理——列表、创建、更新、执行、启停、删除，以及策略白名单的加/移。
 * 策略与白名单按 platform_id 生效（影响该机器人下所有群），因此本页不传 group_id，页面顶部隐藏「当前群」选择器。
 *
 * 使用的真实接口与字段（全部来自 qgm2/interfaces/astrbot/web_handlers.py，不猜字段）：
 *  - GET  auto-approval/list?platform_id[&force=true] → {strategies:[{strategy_id, remark, is_enable, enabled,
 *         group_ids[], group_openids[], group_count, group_mode('id'|'openid'|'mixed'), whitelist_user_count,
 *         expire_in_days, created_at, updated_at}], data}
 *      注：列表接口不返回 expire_at 与白名单明细，只给 expire_in_days 与 whitelist_user_count，页面不伪造明细。
 *  - POST auto-approval/create {platform_id, body:{is_enable:'on'|'off', remark, group_ids?:[int],
 *         group_openids?:[str], expire_at?:RFC3339}} → {data}
 *  - POST auto-approval/update {platform_id, strategy_id, body:{...同上}} → {data}
 *  - POST auto-approval/delete {platform_id, strategy_id} → {data}
 *  - POST auto-approval/execute {platform_id, strategy_id} → {data}
 *  - POST auto-approval/toggle {platform_id, strategy_id, enabled:bool} → {data}
 *  - POST auto-approval/whitelist {platform_id, strategy_id, body:{op:'add'|'del', whitelist_users:[str]}} → {data}
 *      （body 是传给 QQ 接口的 body；白名单 QQ 号必须是纯数字，与 approval/whitelist 的后端校验口径一致）
 *
 * 约定：所有写操作都在页面内 uiConfirm 二次确认 + withPending 按钮防重 + toast + 刷新列表；
 *      删除放在卡片内折叠的 danger-zone 里；加载态 / 空态 / 错误重试都在本页内闭环；
 *      不反向 import app.js（跳转只用 ctx）；不发明不存在的接口或字段。
 * 契约：export async function render(v, ctx)。
 */
import { apiGet, apiPost } from '../api.js';
import {
  $, esc, fmtTime, loadingBlock, errorBlock, withPending, preBlock,
  toast, uiPrompt, uiConfirm, kvGrid, dangerFold, pill, progressBar, emptyState,
} from '../ui.js';
import { S } from '../state.js';
import { scopeSection, scopeTag } from '../scope.js';

/* 页面模块级状态（切页/刷新后保留列表缓存与正在编辑的策略 id，避免重绘丢编辑态） */
const AA = { botId: '', list: [], editing: '', mixedNote: '' };

/* 后端 group_mode 语义 → 中文（值来自 auto-approval/list 的 group_mode 字段） */
const GROUP_MODE_CN = { id: '群号（group_ids）', openid: '群 OpenID（group_openids）', mixed: '群号 + 群 OpenID（mixed）' };

/* 有效期估算：列表接口只返回 expire_in_days 与 created_at（不返回 expire_at）。
 * 剩余天数直接来自 expire_in_days；总时长 = 已过天数（now - created_at）+ 剩余天数，
 * 两者都拿得到才画进度条，拿不到就只显示文字，不编造比例。 */
function expireInfo(s) {
  const rawDays = s.expire_in_days;
  const hasDays = rawDays !== null && rawDays !== undefined && Number.isFinite(Number(rawDays));
  if (!hasDays) return { text: '未设置 / 无法解析', bar: null, tone: '' };
  const left = Number(rawDays);
  if (left < 0) return { text: `已过期 ${Math.abs(left)} 天`, bar: null, tone: 'err' };
  const tone = left <= 3 ? 'err' : (left <= 7 ? 'warn' : 'ok');
  let createdMs = NaN;
  if (s.created_at !== null && s.created_at !== undefined && s.created_at !== '') {
    if (typeof s.created_at === 'number') createdMs = s.created_at < 1e12 ? s.created_at * 1000 : s.created_at;
    else createdMs = new Date(s.created_at).getTime();
  }
  if (!Number.isFinite(createdMs)) return { text: `剩余 ${left} 天`, bar: null, tone };
  const elapsed = Math.max(0, (Date.now() - createdMs) / 86400000);
  const total = elapsed + left;
  if (!(total > 0)) return { text: `剩余 ${left} 天`, bar: null, tone };
  return {
    text: `剩余 ${left} 天`,
    tone,
    bar: { value: left, max: total, tone, display: `剩余 ${Math.round(left)} 天 / 约 ${Math.round(total)} 天` },
  };
}

/* 单个策略卡片：头部状态胶囊 → 备注 → 关键指标（关联群 / 白名单 / 有效期进度）→ 键值明细
 * → 关联群明细折叠 → 分组操作（主要 / 次要 / 白名单）→ 折叠危险区（删除） */
function strategyCardHtml(s) {
  const sid = String(s.strategy_id || '');
  const on = !!(s.enabled ?? s.is_enable);
  const mode = String(s.group_mode || '');
  const gids = Array.isArray(s.group_ids) ? s.group_ids : [];
  const gopens = Array.isArray(s.group_openids) ? s.group_openids : [];
  const groupCount = s.group_count ?? (gids.length + gopens.length);
  const wlCount = Number(s.whitelist_user_count ?? 0) || 0;
  const exp = expireInfo(s);
  const sidAttr = esc(sid);
  const modePill = mode ? pill(GROUP_MODE_CN[mode] || mode, 'info', { icon: '▦' }) : '';
  return `<article class="aa-card" data-sid="${sidAttr}"${AA.editing && AA.editing === sid ? ' data-editing="1"' : ''}>
      <div class="aa-head">
        <span class="aa-sid">策略 ${esc(sid || '(无 strategy_id)')}</span>
        ${pill(on ? '已启用' : '未启用', on ? 'ok' : 'err')}
        ${pill(exp.text, exp.tone)}
        ${AA.editing && AA.editing === sid ? pill('编辑中', 'info', { icon: '✎' }) : ''}
      </div>
      <div class="aa-remark">备注：${esc(s.remark || '（未填写）')}</div>
      <div class="aa-stats">
        <div class="aa-stat"><span class="aa-k">关联群</span><span class="aa-v">${esc(groupCount)}</span>${modePill}</div>
        <div class="aa-stat"><span class="aa-k">白名单 QQ</span><span class="aa-v">${esc(wlCount)}</span>${pill(wlCount ? '名单已配置' : '名单为空', wlCount ? 'info' : '', { icon: '☰' })}</div>
        <div class="aa-stat"><span class="aa-k">有效期（expire_in_days）</span><span class="aa-v">${esc(exp.text)}</span>
          ${exp.bar ? progressBar(exp.bar.value, exp.bar.max, { tone: exp.bar.tone, display: exp.bar.display, thin: true, ariaLabel: '策略有效期剩余比例（按 created_at 与 expire_in_days 估算）' }) : '<span class="muted small">列表接口未返回 expire_at，无法计算总时长</span>'}
        </div>
      </div>
      ${kvGrid([
        { k: '策略 ID（strategy_id）', v: sid, mono: true, wrap: true },
        { k: '生效状态（enabled / is_enable）', v: on ? '已启用' : '未启用' },
        { k: '关联群数（group_count）', v: String(groupCount) },
        { k: '关联格式（group_mode）', v: GROUP_MODE_CN[mode] || mode || '' },
        { k: '白名单 QQ 数（whitelist_user_count）', v: String(wlCount) },
        { k: '有效期（expire_in_days）', v: exp.text },
        { k: '创建时间（created_at）', v: s.created_at ? fmtTime(s.created_at) : '' },
        { k: '更新时间（updated_at）', v: s.updated_at ? fmtTime(s.updated_at) : '' },
      ])}
      <details class="mini-fold">
        <summary>关联群明细（group_ids ${gids.length} · group_openids ${gopens.length}）</summary>
        <div class="mini-fold-body">
          <div class="muted small">group_ids</div>
          ${preBlock(gids, '（无群号）')}
          <div class="muted small">group_openids</div>
          ${preBlock(gopens, '（无群 OpenID）')}
        </div>
      </details>
      <div class="aa-ops">
        <span class="aa-ops-k">主要</span>
        <button class="btn small" type="button" data-aa-exec="${sidAttr}">执行</button>
        <span class="aa-sep" aria-hidden="true"></span>
        <span class="aa-ops-k">策略</span>
        <button class="btn small ghost" type="button" data-aa-edit="${sidAttr}">编辑</button>
        <button class="btn small ghost" type="button" data-aa-toggle="${sidAttr}" data-on="${on ? '1' : '0'}">${on ? '停用' : '启用'}</button>
        <span class="aa-sep" aria-hidden="true"></span>
        <span class="aa-ops-k">白名单</span>
        <button class="btn small ghost" type="button" data-aa-wl="add" data-sid="${sidAttr}">加白名单</button>
        <button class="btn small ghost" type="button" data-aa-wl="del" data-sid="${sidAttr}">移白名单</button>
      </div>
      ${dangerFold('危险操作：删除该策略', `
        <div class="muted small">POST auto-approval/delete {platform_id, strategy_id}：删除后该策略不再生效，且不可恢复。</div>
        <div class="row" style="margin:0"><button class="btn danger small" type="button" data-aa-del="${sidAttr}">删除策略</button></div>`)}
    </article>`;
}

/* 表单面板 HTML：真实字段（remark / is_enable / expire_at / group_ids·group_openids）+ 高级 JSON body 覆盖 */
function formPanelHtml() {
  return `<div class="panel" id="aaFormPanel">
      <h3>新建 / 更新策略 ${scopeTag('bot', '当前机器人')}</h3>
      <div class="form-grid">
        <label class="field span2"><span>备注 remark（最长 255）</span>
          <input id="aaRemark" type="text" maxlength="255" placeholder="例如：新群友自动放行" autocomplete="off"></label>
        <label class="field"><span>初始状态 is_enable</span>
          <select id="aaEnabled"><option value="1" selected>启用（on）</option><option value="0">停用（off）</option></select></label>
        <label class="field"><span>有效期至 expire_at（可留空，RFC3339）</span>
          <input id="aaExpire" type="text" placeholder="2026-01-01T00:00:00Z" autocomplete="off"></label>
        <label class="field"><span>关联群格式</span>
          <select id="aaMode"><option value="id">群号 → group_ids（纯数字）</option><option value="openid">群 OpenID → group_openids</option></select></label>
        <label class="field span2"><span>关联群（逗号 / 空格分隔；更新时留空表示不改动关联群）</span>
          <textarea id="aaGroups" rows="2" placeholder="123456789, 987654321"></textarea></label>
        <details class="mini-fold span2" id="aaAdvFold">
          <summary>高级：直接提交 body（JSON 覆盖，可选）</summary>
          <div class="mini-fold-body">
            <textarea id="aaBody" rows="4" spellcheck="false" placeholder='{"is_enable":"on","remark":"","group_ids":[123456789]}'></textarea>
            <div class="muted small">与表单生成的 body 浅合并（同键以此处为准）；只使用 handler 真实字段：is_enable / remark / group_ids / group_openids / expire_at。</div>
          </div>
        </details>
      </div>
      <div class="row" style="margin:10px 0 0">
        <button class="btn" type="button" id="aaSubmit">创建策略</button>
        <button class="btn ghost hidden" type="button" id="aaCancelEdit">取消编辑</button>
        <span class="muted small" id="aaFormHint"></span>
      </div>
    </div>`;
}

/* 表单模式（新建 / 编辑）文案同步：不改数据，只改按钮文案与提示 */
function syncFormMode() {
  const sid = AA.editing;
  const submit = $('#aaSubmit'), cancel = $('#aaCancelEdit'), hint = $('#aaFormHint');
  if (submit) submit.textContent = sid ? '保存修改' : '创建策略';
  if (cancel) cancel.classList.toggle('hidden', !sid);
  if (hint) {
    hint.textContent = sid
      ? `正在编辑策略 ${sid} → POST auto-approval/update {platform_id, strategy_id, body}${AA.mixedNote ? ' · ' + AA.mixedNote : ''}`
      : 'POST auto-approval/create {platform_id, body}';
  }
}

/* 清空表单（新建默认态：启用 + 群号格式） */
function resetForm() {
  const r = $('#aaRemark'), e = $('#aaEnabled'), x = $('#aaExpire'), m = $('#aaMode'), g = $('#aaGroups'), b = $('#aaBody');
  if (r) r.value = '';
  if (e) e.value = '1';
  if (x) x.value = '';
  if (m) m.value = 'id';
  if (g) g.value = '';
  if (b) b.value = '';
  AA.mixedNote = '';
}

/* 只重绘策略列表区（不重新请求接口）：用于编辑态高亮/按钮文案刷新 */
function repaintList() {
  const box = $('#aaList');
  if (!box) return;
  syncSummary();
  if (!AA.list.length) {
    box.innerHTML = emptyState('当前机器人暂无自动审批策略', '可在下方表单创建第一条策略（按 platform_id 生效，影响该机器人下所有群）', '', '⇄');
    return;
  }
  box.innerHTML = `<div class="aa-list">${AA.list.map(strategyCardHtml).join('')}</div>`;
}

/* 列表顶部汇总条：全部由 AA.list 的真实字段统计（不随卡片重绘丢失） */
function syncSummary() {
  const el = $('#aaSummary');
  if (!el) return;
  const total = AA.list.length;
  const on = AA.list.filter(s => !!(s.enabled ?? s.is_enable)).length;
  const wl = AA.list.reduce((n, s) => n + (Number(s.whitelist_user_count) || 0), 0);
  const groups = AA.list.reduce((n, s) => n + (Number(s.group_count ?? ((Array.isArray(s.group_ids) ? s.group_ids.length : 0) + (Array.isArray(s.group_openids) ? s.group_openids.length : 0))) || 0), 0);
  el.innerHTML = pill(`策略 ${total} 条`, 'info', { icon: '⇄' })
    + pill(`已启用 ${on}`, on ? 'ok' : '')
    + pill(`白名单合计 ${wl}`, wl ? 'violet' : '')
    + pill(`关联群引用 ${groups}`, '')
    + `<span class="muted small">按当前机器人（platform_id）统计</span>`;
}

/* 读取并校验表单，组装真实 body；返回 { body, tokens, hasGroupKey } 或 { error } */
function readForm() {
  const remark = ($('#aaRemark')?.value || '').trim();
  const enabled = ($('#aaEnabled')?.value || '1') === '1';
  const expire = ($('#aaExpire')?.value || '').trim();
  const mode = $('#aaMode')?.value === 'openid' ? 'openid' : 'id';
  const tokens = ($('#aaGroups')?.value || '').split(/[\s,，]+/).map(t => t.trim()).filter(Boolean);
  const rawBody = ($('#aaBody')?.value || '').trim();
  const body = { is_enable: enabled ? 'on' : 'off', remark };
  if (expire) {
    if (isNaN(new Date(expire))) return { error: '有效期 expire_at 需为 RFC3339 时间，例如 2026-01-01T00:00:00Z' };
    body.expire_at = expire;
  }
  if (tokens.length) {
    if (mode === 'id') {
      const bad = tokens.filter(t => !/^\d+$/.test(t));
      if (bad.length) return { error: `群号必须是纯数字（group_ids）：${bad.slice(0, 5).join(', ')}；若填的是群 OpenID 请把「关联群格式」切成群 OpenID` };
      body.group_ids = tokens.map(t => Number(t));
    } else {
      body.group_openids = tokens;
    }
  }
  if (rawBody) {
    let adv = null;
    try { adv = JSON.parse(rawBody); } catch (e) { return { error: '高级 JSON 解析失败：' + e.message }; }
    if (!adv || typeof adv !== 'object' || Array.isArray(adv)) return { error: '高级 JSON 必须是对象（{...}）' };
    Object.assign(body, adv);
  }
  const hasGroupKey = 'group_ids' in body || 'group_openids' in body;
  return { body, tokens, hasGroupKey };
}

/* 加载策略列表：失败给出重试按钮；force=true 时带 force 透传给后端绕过其 10 秒缓存 */
async function loadList(pid, force = false) {
  const box = $('#aaList');
  if (!box) return;
  box.innerHTML = loadingBlock('自动审批策略加载中…');
  try {
    const params = force ? { platform_id: pid, force: 'true' } : { platform_id: pid };
    const r = await apiGet('auto-approval/list', params);
    AA.list = r.strategies || (r.data && (r.data.strategies || r.data.list)) || [];
    // 正在编辑的策略已不存在（被删除/换机器人/后端列表变化）→ 退出编辑态，避免提交失效 strategy_id
    if (AA.editing && !AA.list.some(s => String(s.strategy_id || '') === AA.editing)) {
      AA.editing = ''; AA.mixedNote = ''; resetForm(); syncFormMode();
    }
    repaintList();
  } catch (e) {
    AA.list = [];
    box.innerHTML = errorBlock('自动审批策略加载失败：' + (e.message || '请求失败'), 'data-aa-retry="list"');
  }
}

/* 进入编辑态：把策略真实字段回填到表单（列表接口不返回 expire_at，因此有效期留空 = 不修改） */
function startEdit(sid) {
  const s = AA.list.find(x => String(x.strategy_id || '') === sid);
  if (!s) return toast('未找到该策略，请先刷新列表', true);
  AA.editing = sid;
  const gids = Array.isArray(s.group_ids) ? s.group_ids : [];
  const gopens = Array.isArray(s.group_openids) ? s.group_openids : [];
  const openidOnly = gopens.length > 0 && gids.length === 0;
  AA.mixedNote = gids.length && gopens.length ? '该策略为 mixed：表单只回填群号，群 OpenID 请用高级 JSON 修改' : '';
  const r = $('#aaRemark'), e = $('#aaEnabled'), x = $('#aaExpire'), m = $('#aaMode'), g = $('#aaGroups'), b = $('#aaBody');
  if (r) r.value = s.remark || '';
  if (e) e.value = (s.enabled ?? s.is_enable) ? '1' : '0';
  if (x) x.value = '';
  if (m) m.value = openidOnly ? 'openid' : 'id';
  if (g) g.value = (openidOnly ? gopens : gids).join(', ');
  if (b) b.value = '';
  syncFormMode();
  repaintList();
  r?.focus();
}

/* 取消编辑：清空编辑态并回到新建默认表单 */
function cancelEdit() {
  AA.editing = '';
  resetForm();
  syncFormMode();
  repaintList();
}

/* 提交表单：创建或更新（都先 uiConfirm 展示将要提交的 body）。
 * 注意：表单按钮在写操作后仍然留在 DOM 里，withPending 结束时会把按钮文案恢复成旧值，
 * 所以「成功后的表单复位 / 按钮文案切换」必须放在 withPending 返回之后（用 done 标记），否则会被覆盖。 */
async function submitForm(btn, pid) {
  const f = readForm();
  if (f.error) return toast(f.error, true);
  if (AA.editing) {
    const sid = AA.editing;
    const ok = await uiConfirm(
      `确认更新自动审批策略 ${sid}？\nPOST auto-approval/update\n提交 body：${JSON.stringify(f.body)}`,
      '更新自动审批策略', '确认更新', '取消');
    if (!ok) return;
    let done = false;
    await withPending(btn, async () => {
      try {
        await apiPost('auto-approval/update', { platform_id: pid, strategy_id: sid, body: f.body });
        done = true;
      } catch (e) { toast(e.message, true); }
    }, '保存中…');
    if (!done) return;
    toast('策略已更新');
    AA.editing = ''; AA.mixedNote = '';
    resetForm(); syncFormMode();
    // 强制刷新：后端 _auto_approval_request 不清理 10 秒列表缓存，避免更新后看到旧数据
    await loadList(pid, true);
    return;
  }
  if (!f.tokens.length && !f.hasGroupKey) return toast('至少填写一个关联群（群号或群 OpenID）', true);
  const ok = await uiConfirm(
    `确认创建自动审批策略？\nPOST auto-approval/create\n提交 body：${JSON.stringify(f.body)}`,
    '创建自动审批策略', '确认创建', '取消');
  if (!ok) return;
  let done = false;
  await withPending(btn, async () => {
    try {
      await apiPost('auto-approval/create', { platform_id: pid, body: f.body });
      done = true;
    } catch (e) { toast(e.message, true); }
  }, '创建中…');
  if (!done) return;
  toast('策略已创建');
  resetForm(); syncFormMode();
  await loadList(pid, true);
}

/* 启停策略 */
async function doToggle(btn, pid) {
  const sid = btn.dataset.aaToggle;
  const on = btn.dataset.on === '1';
  const next = !on;
  const ok = await uiConfirm(
    `确认${next ? '启用' : '停用'}策略 ${sid}？\n策略启停按当前机器人（platform_id）生效，影响该机器人下所有群。`,
    `${next ? '启用' : '停用'}自动审批策略`, next ? '确认启用' : '确认停用', '取消');
  if (!ok) return;
  await withPending(btn, async () => {
    try {
      await apiPost('auto-approval/toggle', { platform_id: pid, strategy_id: sid, enabled: next });
      toast(next ? '策略已启用' : '策略已停用');
      // 强制刷新：与其他写操作口径一致，确保列表状态与服务端一致
      await loadList(pid, true);
    } catch (e) { toast(e.message, true); }
  }, '提交中…');
}

/* 立即执行策略（影响真实入群申请，二次确认文案写明不可撤销） */
async function doExecute(btn, pid) {
  const sid = btn.dataset.aaExec;
  const ok = await uiConfirm(
    `确认立即执行策略 ${sid}？\n将按该策略配置向 QQ 接口提交自动审批，审批结果由 QQ 接口返回，执行后不可撤销。`,
    '执行自动审批策略', '确认执行', '取消');
  if (!ok) return;
  await withPending(btn, async () => {
    try {
      await apiPost('auto-approval/execute', { platform_id: pid, strategy_id: sid });
      toast('策略已执行');
      // 强制刷新列表（执行不改变字段，但可让后端返回的最新 audit/状态可见）
      await loadList(pid, true);
    } catch (e) { toast(e.message, true); }
  }, '执行中…');
}

/* 白名单加/移：uiPrompt 输入 QQ 号 → 校验纯数字 → uiConfirm → 提交 */
async function doWhitelist(btn, pid) {
  const sid = btn.dataset.sid;
  const op = btn.dataset.aaWl === 'del' ? 'del' : 'add';
  const label = op === 'add' ? '加入' : '移出';
  const raw = await uiPrompt(
    `输入要${label}策略 ${sid} 白名单的 QQ 号（逗号 / 空格分隔，仅纯数字）\nPOST auto-approval/whitelist {platform_id, strategy_id, body:{op, whitelist_users}}`,
    '', `${label}自动审批白名单`);
  if (raw === null) return;
  const users = String(raw).split(/[\s,，]+/).map(t => t.trim()).filter(Boolean);
  if (!users.length) return toast('未输入任何 QQ 号', true);
  const bad = users.filter(u => !/^\d+$/.test(u));
  if (bad.length) return toast(`以下不是纯数字 QQ 号：${bad.slice(0, 5).join(', ')}`, true);
  const ok = await uiConfirm(
    `确认${op === 'add' ? '添加' : '移除'} ${users.length} 个 QQ 号到策略 ${sid} 的自动审批白名单？\n提交 body：${JSON.stringify({ op, whitelist_users: users })}`,
    `${label}白名单`, `确认${label}`, '取消');
  if (!ok) return;
  await withPending(btn, async () => {
    try {
      const r = await apiPost('auto-approval/whitelist', { platform_id: pid, strategy_id: sid, body: { op, whitelist_users: users } });
      toast(r.message || `已提交白名单${label}（${users.length} 个 QQ 号）`);
      // 强制刷新：whitelist_user_count 需立即反映（后端列表有 10 秒缓存）
      await loadList(pid, true);
    } catch (e) { toast(e.message, true); }
  }, '提交中…');
}

/* 删除策略（危险操作，需二次确认；删除后清空编辑态） */
async function doDelete(btn, pid) {
  const sid = btn.dataset.aaDel;
  const ok = await uiConfirm(
    `确认删除自动审批策略 ${sid}？\nPOST auto-approval/delete {platform_id, strategy_id}\n删除后该策略不再生效，且不可恢复。`,
    '删除自动审批策略', '确认删除', '取消');
  if (!ok) return;
  await withPending(btn, async () => {
    try {
      await apiPost('auto-approval/delete', { platform_id: pid, strategy_id: sid });
      toast('策略已删除');
      if (AA.editing === sid) { AA.editing = ''; AA.mixedNote = ''; resetForm(); syncFormMode(); }
      await loadList(pid, true);
    } catch (e) { toast(e.message, true); }
  }, '删除中…');
}

export async function render(v, ctx) {
  const pid = String(S.botId || '');
  // 切换机器人时清掉上一台机器人的编辑态，避免把 A 机器人的策略 id 提交到 B 机器人
  if (AA.botId !== pid) { AA.editing = ''; AA.mixedNote = ''; AA.list = []; }
  AA.botId = pid;
  if (!pid) {
    // 无机器人（platform_id）时给出明确提示，不发起任何依赖 platform_id 的请求
    v.innerHTML = `<div class="page-title"><h2>自动审批</h2><p>仅当前机器人（platform_id）：QQ 自动审批策略与白名单管理</p></div>
      <div class="scope-note" data-tone="bot">${scopeTag('bot', '当前机器人')}<span>未发现机器人记录：<code>/groups</code> 没有返回任何 <code>platform_id</code>。请先让机器人加入至少一个群，再回到本页。</span></div>
      <div class="panel"><div class="empty">未发现机器人记录：请先让机器人加入至少一个群，或检查 /groups 返回</div></div>`;
    return;
  }
  v.innerHTML = `<div class="page-title"><h2>自动审批</h2><p>仅当前机器人（platform_id）：策略列表 / 创建 / 更新 / 执行 / 启停 / 删除与白名单管理</p></div>
    ${scopeSection('bot', '当前机器人（platform_id）', `自动审批 · ${pid}`,
      '自动审批策略与白名单按当前机器人（platform_id）生效，影响该机器人下所有群，与顶部群选择无关', `
      <div class="panel">
        <h3>策略列表 ${scopeTag('bot', '当前机器人')}</h3>
        <div class="row rec-toolbar">
          <button class="btn small ghost" type="button" id="aaRefresh">刷新列表（强制）</button>
          <span class="muted small">GET auto-approval/list?platform_id；列表接口不返回白名单明细与 expire_at，页面只展示真实返回的 whitelist_user_count / expire_in_days</span>
        </div>
        <div class="rec-sum" id="aaSummary"></div>
        <div id="aaList">${loadingBlock('自动审批策略加载中…')}</div>
      </div>
      ${formPanelHtml()}`)}`;

  // 列表事件委托（内部会重绘，绑定在稳定容器上）
  $('#aaList')?.addEventListener('click', (e) => {
    const t = e.target.closest('button');
    if (!t) return;
    if (t.dataset.aaRetry) return void loadList(pid, true);
    if (t.dataset.aaEdit !== undefined) return void startEdit(t.dataset.aaEdit);
    if (t.dataset.aaToggle !== undefined) return void doToggle(t, pid);
    if (t.dataset.aaExec !== undefined) return void doExecute(t, pid);
    if (t.dataset.aaWl !== undefined) return void doWhitelist(t, pid);
    if (t.dataset.aaDel !== undefined) return void doDelete(t, pid);
  });
  $('#aaRefresh')?.addEventListener('click', () => loadList(pid, true));
  $('#aaSubmit')?.addEventListener('click', (e) => submitForm(e.currentTarget, pid));
  $('#aaCancelEdit')?.addEventListener('click', () => cancelEdit());

  syncFormMode();
  await loadList(pid);
}
