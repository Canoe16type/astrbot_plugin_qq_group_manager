/* settingsform.js —— 设置表单引擎（全局设置页 / 本群设置页共用的唯一实现）。
 * 职责：把「字段目录 + 当前值 + 默认值」渲染成可搜索、可校验、带未保存保护的表单，并统一处理保存/撤销/恢复默认。
 * 依赖方向：state.js → ui.js → 本文件；不 import app.js，也不直接发请求（保存动作由调用方以 onSave 注入），无循环依赖。
 * 设计约束：
 *  - 只渲染调用方给的真实字段（全局来自 /config/schema，本群来自 GROUP_FIELDS），不发明字段、不伪造控件；
 *  - 复杂结构（type:'json'）只读展示 JSON + 说明，不生成编辑控件；
 *  - 保存只提交「与基线不同」的字段（最小载荷），保存失败时保留输入与未保存状态；
 *  - 切页/切群/刷新由 app.js 调 setDirtyChoice() 三选一（放弃并切换 / 留在当前 / 保存并切换），不硬拦截。
 */
import { $, esc, toast, uiModal, uiConfirm, jsonTree, progressBar } from './ui.js';
import { enumLabel } from './fieldsets.js';

/* 表单运行时状态（模块级：切页保留未保存修改，直到用户保存/放弃） */
export const SET_STATE = {
  mode: '', scopeKey: '', baseline: {}, values: {}, dirty: new Set(), errors: {},
  q: '', onlyCommon: false, saving: false, cfg: null, host: null,
};

/* ---------- 对外状态查询（app.js 的未保存保护用） ---------- */
export function setHasUnsaved() { return SET_STATE.dirty.size > 0; }
export function setMode() { return SET_STATE.mode; }
export function setResetUnsaved() {
  SET_STATE.values = clone(SET_STATE.baseline);
  SET_STATE.dirty = new Set();
  SET_STATE.errors = {};
}
function clone(v) { try { return JSON.parse(JSON.stringify(v)); } catch (_) { return { ...v }; } }

/* 未保存三选一（与模板页 tplDirtyChoice 同款交互）：返回 'ok' 保存并切换 / 'cancel' 留在当前 / 'extra'→ 放弃并切换 */
export async function setDirtyChoice(action) {
  if (!setHasUnsaved()) return 'discard';
  const res = await uiModal({
    title: '未保存的设置修改',
    message: `当前有 ${SET_STATE.dirty.size} 项设置未保存。\n“留在当前”会保留这些修改；\n“放弃并切换”会丢弃修改并继续${action}；\n“保存并切换”会先保存，成功后再${action}。`,
    okText: '放弃并切换', cancelText: '留在当前', extraText: '保存并切换', okClass: 'danger',
  });
  // uiModal 三按钮解析值：确定='ok'、取消=false、第三个按钮='extra'
  if (res === 'extra') return 'save';
  if (res === false || res === 'cancel') return 'cancel';
  return 'discard';
}

/* ---------- 值读写 ---------- */
function readControl(el) {
  const t = el.dataset.setType;
  if (t === 'bool') return !!el.checked;
  if (t === 'int' || t === 'float') return el.value === '' ? '' : Number(el.value);
  if (t === 'str_list') {
    if (el.dataset.lexPicker === '1') {
      const checked = [...el.querySelectorAll('input[type=checkbox]:checked')].map(x => x.value);
      const base = Array.isArray(SET_STATE.baseline[el.dataset.setKey]) ? SET_STATE.baseline[el.dataset.setKey] : [];
      // 保持已有顺序稳定，新勾选追加到末尾，避免顺序变化被误判为未保存
      return base.filter(x => checked.includes(x)).concat(checked.filter(x => !base.includes(x)));
    }
    return String(el.value || '').split(/\r?\n/).map(s => s.trim()).filter(Boolean);
  }
  return String(el.value ?? '');
}
function sameValue(a, b) {
  if (Array.isArray(a) || Array.isArray(b)) {
    const x = Array.isArray(a) ? a : [], y = Array.isArray(b) ? b : [];
    return x.length === y.length && x.every((v, i) => String(v) === String(y[i]));
  }
  if (typeof a === 'number' || typeof b === 'number') return Number(a) === Number(b);
  return String(a ?? '') === String(b ?? '');
}

/* ---------- 前端校验（与后端 GLOBAL_SCHEMA / GROUP_SCHEMA 的类型与区间一致） ---------- */
export function validateField(f, v) {
  if (!f || f.type === 'json' || f.type === 'bool') return '';
  if (f.type === 'int' || f.type === 'float') {
    if (v === '' || v === null || v === undefined || Number.isNaN(Number(v))) return '请输入数字';
    const n = Number(v);
    if (f.type === 'int' && !Number.isInteger(n)) return '必须是整数';
    if (f.min !== undefined && n < f.min) return `不能小于 ${f.min}`;
    if (f.max !== undefined && n > f.max) return `不能大于 ${f.max}`;
    return '';
  }
  if (f.type === 'enum') return (f.options || []).map(String).includes(String(v)) ? '' : '不在可选范围内';
  if (f.type === 'str_list') {
    if (!Array.isArray(v)) return '格式错误（应为列表）';
    if (v.length > 500) return '条目过多（最多 500 条）';
    if (v.some(x => String(x).length > 100)) return '单条最长 100 字符';
    return '';
  }
  if (f.type === 'str' || f.type === 'select_provider') {
    if (typeof v !== 'string') return '必须是文本';
    if (f.maxlen && v.length > f.maxlen) return `最多 ${f.maxlen} 字符`;
    return '';
  }
  return '';
}

/* ---------- 渲染：单字段 ---------- */
/* 字段类型图标：让长表单里一眼分辨开关 / 数字 / 文本 / 列表 / 枚举 / 只读结构 */
const SET_ICON = { bool: '◉', int: '#', float: '≈', str: 'A', str_list: '≡', enum: '▤', select_provider: '◈', json: '{}' };
function setIcon(f) { return `<span class="set-ic" aria-hidden="true">${esc(SET_ICON[f.type] || '•')}</span>`; }
function ctlId(f) { return 'set_' + f.key; }
function modBadge(f) { return `<span class="badge warn set-mod${SET_STATE.dirty.has(f.key) ? '' : ' hidden'}" data-set-mod="${esc(f.key)}">已修改</span>`; }
function errLine(f) { return `<div class="set-err" data-set-err="${esc(f.key)}"${SET_STATE.errors[f.key] ? '' : ' hidden'}>${esc(SET_STATE.errors[f.key] || '')}</div>`; }
/* 默认值提示（只读展示后端真源 def，不参与提交） */
function defText(f) {
  if (f.type === 'json' || f.def === undefined || f.def === null) return '';
  if (f.type === 'bool') return `默认：<b>${f.def ? '开启' : '关闭'}</b>`;
  if (Array.isArray(f.def)) return `默认：<b>${f.def.length} 条</b>`;
  if (String(f.def) === '') return '默认：<b>（空）</b>';
  return `默认：<b>${esc(String(f.def))}</b>`;
}
function hintLine(f) {
  const d = defText(f);
  if (!f.hint && !d) return '';
  return `<div class="muted small set-hint">${f.hint ? esc(f.hint) : ''}${d ? `<span class="set-default">${d}</span>` : ''}</div>`;
}

function fieldHtml(f) {
  const v = SET_STATE.values[f.key];
  const id = ctlId(f);
  const commonAttr = `id="${id}" data-set-key="${esc(f.key)}" data-set-type="${esc(f.type)}"`;
  if (f.type === 'json') {
    // 复杂结构只读：优先用 jsonTree（可折叠 / 可复制），非对象值退回等宽文本
    let val = v;
    if (typeof val === 'string') { try { const p = JSON.parse(val); if (p && typeof p === 'object') val = p; } catch (_) { /* 非 JSON 文本按原文展示 */ } }
    let tree = '';
    if (val !== null && typeof val === 'object') tree = jsonTree(val, { title: f.key, expand: 1, maxStr: 100 });
    else {
      const txt = String(v ?? '');
      tree = txt ? `<pre class="mono wrap-any">${esc(txt)}</pre>` : '<div class="muted small">（空）</div>';
    }
    return `<div class="set-field set-field-json span2" data-set-field="${esc(f.key)}">
      <div class="set-head"><span class="set-label">${setIcon(f)}${esc(f.label)}</span><span class="badge">只读 · 复杂结构</span></div>
      ${tree}
      <div class="muted small set-hint">${esc(f.hint || '该项为列表/对象等复杂结构')}；页面只读展示当前值，不生成编辑控件，如需修改请到 AstrBot 插件配置。</div>
    </div>`;
  }
  if (f.type === 'bool') {
    return `<div class="set-field set-field-bool" data-set-field="${esc(f.key)}">
      <label class="set-switch" title="${esc(f.hint || f.label)}">
        <input type="checkbox" ${commonAttr} ${v ? 'checked' : ''}>
        <span class="set-switch-ui" aria-hidden="true"></span>
        <span class="set-switch-txt">${setIcon(f)}${esc(f.label)}</span>
      </label>
      <div class="set-head"><span class="set-key mono">${esc(f.key)}</span>${modBadge(f)}</div>
      ${hintLine(f)}${errLine(f)}
    </div>`;
  }
  // 启用的词库：图形化多选（来自 GET /lexicons 的全局词库），不再让用户手打词库名
  if (f.key === 'enabled_lexicons' && f.type === 'str_list') {
    const selected = Array.isArray(v) ? v.map(String) : [];
    const lex = Array.isArray(SET_STATE.cfg && SET_STATE.cfg.lexicons) ? SET_STATE.cfg.lexicons : [];
    const seen = new Set();
    const opts = lex.map(l => {
      const name = typeof l === 'string' ? l : String(l.name || l.title || l.id || '');
      const d = (l && typeof l === 'object') ? (l.data || {}) : {};
      const arr = Array.isArray(d.words) ? d.words : Array.isArray(d.entries) ? d.entries : Array.isArray(d.keywords) ? d.keywords : [];
      const cnt = (l && (l.count ?? l.size ?? l.words)) ?? (arr.length || null);
      const rec = { name, count: cnt, source: (l && (l.source || l.kind || d.source)) || '', enabled: !l || l.enabled !== false };
      if (name) seen.add(name); return rec;
    }).filter(o => o.name);
    // 已保存但不在当前词库列表中的名称保留并标记，避免静默丢失
    for (const name of selected) if (name && !seen.has(name)) { opts.push({ name, count: null, source: '未知/已删除', enabled: false, missing: true }); seen.add(name); }
    return `<div class="set-field span2" data-set-field="enabled_lexicons">
      <div class="set-head"><label class="set-label" for="${id}">${setIcon(f)}${esc(f.label)}</label><span class="set-key mono">${esc(f.key)}</span>${modBadge(f)}</div>
      <div class="set-lex-picker" id="${id}" data-set-key="enabled_lexicons" data-set-type="str_list" data-lex-picker="1">
        <div class="set-lex-toolbar">
          <span class="muted small">勾选本群要启用的全局词库（${opts.length} 个词库，已选 <b data-lex-count>${selected.length}</b> 个）</span>
          <span class="row" style="margin:0"><button type="button" class="btn small ghost" data-lex-act="all">全选</button><button type="button" class="btn small ghost" data-lex-act="none">清空</button></span>
        </div>
        <div class="set-lex-grid">${opts.map(o => `<label class="set-lex-opt${selected.includes(o.name) ? ' is-on' : ''}" title="${esc(o.name)}">
          <input type="checkbox" value="${esc(o.name)}" ${selected.includes(o.name) ? 'checked' : ''}>
          <span class="set-lex-main"><span class="set-lex-name">${esc(o.name)}</span>
            <span class="set-lex-meta">${o.count !== null ? `${esc(String(o.count))} 条` : '词条数未知'}${o.source ? ` · ${esc(String(o.source))}` : ''}${o.missing ? ' · 未找到该词库' : ''}</span></span>
        </label>`).join('') || '<div class="set-lex-empty">未获取到全局词库列表，请先到「词库」页确认或重试</div>'}</div>
      </div>
      ${hintLine(f)}${errLine(f)}
    </div>`;
  }
  let control = '';
  if (f.type === 'enum' || f.type === 'select_provider') {
    const opts = f.type === 'select_provider'
      ? [{ value: '', label: f.emptyLabel || '（不指定 / 使用 AstrBot 当前默认）' }].concat(f.options || [])
      : (f.options || []).map(o => ({ value: String(o), label: enumLabel(f.key, o) }));
    control = `<select ${commonAttr}>${opts.map(o => `<option value="${esc(o.value)}"${String(v ?? '') === String(o.value) ? ' selected' : ''}>${esc(o.label)}</option>`).join('')}</select>`;
  } else if (f.type === 'int' || f.type === 'float') {
    const attrs = [`type="number"`, `step="${f.step || (f.type === 'float' ? '0.01' : '1')}"`,
      f.min !== undefined && f.min !== null ? `min="${esc(f.min)}"` : '', f.max !== undefined && f.max !== null ? `max="${esc(f.max)}"` : ''].filter(Boolean).join(' ');
    control = `<input ${attrs} ${commonAttr} value="${esc(v ?? '')}">`;
  } else if (f.type === 'str_list') {
    const lines = Array.isArray(v) ? v.join('\n') : '';
    control = `<textarea rows="${Math.min(6, Math.max(2, (lines.split('\n').length || 1) + 1))}" ${commonAttr} spellcheck="false" placeholder="${esc(f.placeholder || '每行一条')}">${esc(lines)}</textarea>`;
  } else if (f.type === 'str' && (f.maxlen && f.maxlen >= 60)) {
    control = `<textarea rows="3" ${commonAttr} placeholder="${esc(f.placeholder || '')}">${esc(v ?? '')}</textarea>`;
  } else {
    control = `<input type="text" ${commonAttr} value="${esc(v ?? '')}" placeholder="${esc(f.placeholder || '')}">`;
  }
  const span = (f.type === 'str_list' || (f.type === 'str' && f.maxlen >= 60)) ? ' span2' : '';
  return `<div class="set-field${span}" data-set-field="${esc(f.key)}">
    <div class="set-head"><label class="set-label" for="${id}">${setIcon(f)}${esc(f.label)}</label><span class="set-key mono">${esc(f.key)}</span>${modBadge(f)}</div>
    ${control}${hintLine(f)}${errLine(f)}
  </div>`;
}

/* 可见字段：按搜索词（中文名/说明/字段名）与「只看常用项」过滤 */
function visibleGroups() {
  const cfg = SET_STATE.cfg || { groups: [], fields: [] };
  const q = SET_STATE.q.trim().toLowerCase();
  const common = SET_STATE.onlyCommon && cfg.commonKeys ? new Set(cfg.commonKeys) : null;
  const out = [];
  for (const g of cfg.groups) {
    const fields = cfg.fields.filter(f => f.group === g.id
      && (!common || common.has(f.key))
      && (!q || f.key.toLowerCase().includes(q) || String(f.label).toLowerCase().includes(q) || String(f.hint || '').toLowerCase().includes(q)));
    if (fields.length) out.push({ g, fields });
  }
  return out;
}

function listHtml() {
  const groups = visibleGroups();
  const total = groups.reduce((n, x) => n + x.fields.length, 0);
  if (!total) return `<div class="empty">没有匹配“${esc(SET_STATE.q)}”的设置项${SET_STATE.onlyCommon ? '（当前只显示常用项，可关闭该筛选）' : ''}</div>`;
  return groups.map(({ g, fields }) => `<section class="panel set-group" data-set-group="${esc(g.id)}">
      <h3>${esc(g.title)} <span class="badge">${fields.length} 项</span></h3>
      ${g.hint ? `<p class="muted small">${esc(g.hint)}</p>` : ''}
      <div class="form-grid">${fields.map(fieldHtml).join('')}</div>
    </section>`).join('');
}

function dirtySummary() {
  const n = SET_STATE.dirty.size;
  return n ? `已修改 ${n} 项（未保存）` : '没有未保存的修改';
}

/* ---------- 绑定与局部刷新 ---------- */
function refreshList() {
  const host = SET_STATE.host; if (!host) return;
  const box = host.querySelector('#setList'); if (!box) return;
  box.innerHTML = listHtml();
  const m = host.querySelector('#setMatch');
  if (m) {
    const n = visibleGroups().reduce((k, x) => k + x.fields.length, 0);
    m.textContent = `显示 ${n} / ${SET_STATE.cfg.fields.length} 项`;
  }
}
function refreshDirtyUI(el) {
  const host = SET_STATE.host; if (!host) return;
  if (el) {
    const key = el.dataset.setKey;
    const badge = host.querySelector(`[data-set-mod="${key}"]`);
    if (badge) badge.classList.toggle('hidden', !SET_STATE.dirty.has(key));
    const err = host.querySelector(`[data-set-err="${key}"]`);
    if (err) { const msg = SET_STATE.errors[key] || ''; err.textContent = msg; err.classList.toggle('hidden', !msg); }
    if (SET_STATE.errors[key]) el.setAttribute('aria-invalid', 'true'); else el.removeAttribute('aria-invalid');
  }
  const info = host.querySelector('#setDirtyInfo');
  if (info) info.textContent = dirtySummary();
  const cnt = host.querySelector('#setDirtyCount');
  if (cnt) { cnt.textContent = String(SET_STATE.dirty.size); cnt.classList.toggle('hidden', !SET_STATE.dirty.size); }
  const prog = host.querySelector('#setProgress');
  if (prog && SET_STATE.cfg) {
    const editable = SET_STATE.cfg.fields.filter(f => f.type !== 'json').length;
    const n = SET_STATE.dirty.size;
    prog.innerHTML = progressBar(n, editable, {
      label: '修改进度', thin: true, tone: n ? 'warn' : 'info',
      display: n ? `${n} / ${editable} 项待保存` : `0 / ${editable}`,
      ariaLabel: '未保存修改占可编辑字段的比例',
    });
  }
  const save = host.querySelector('#setSaveBtn');
  if (save) save.disabled = !SET_STATE.dirty.size || SET_STATE.saving;
  const undo = host.querySelector('#setUndoBtn');
  if (undo) undo.disabled = !SET_STATE.dirty.size || SET_STATE.saving;
}

function onFieldChange(el) {
  const key = el.dataset.setKey; if (!key) return;
  const f = SET_STATE.cfg.fieldMap[key]; if (!f) return;
  const val = readControl(el);
  SET_STATE.values[key] = val;
  if (el && el.dataset && el.dataset.lexPicker === '1' && Array.isArray(val)) {
    const cnt = el.querySelector('[data-lex-count]'); if (cnt) cnt.textContent = String(val.length);
    el.querySelectorAll('.set-lex-opt').forEach(lb => lb.classList.toggle('is-on', !!lb.querySelector('input')?.checked));
  }
  const msg = validateField(f, val);
  if (msg) SET_STATE.errors[key] = msg; else delete SET_STATE.errors[key];
  const base = SET_STATE.baseline[key];
  const baseNorm = f.type === 'str_list' ? (Array.isArray(base) ? base : []) : base;
  if (sameValue(val, baseNorm)) SET_STATE.dirty.delete(key); else SET_STATE.dirty.add(key);
  refreshDirtyUI(el);
}

function bindHost(host) {
  if (host.dataset.setBound === '1') return;
  host.dataset.setBound = '1';
  const onInput = (e) => { const el = e.target.closest('[data-set-key]'); if (el) onFieldChange(el); };
  host.addEventListener('input', onInput);
  host.addEventListener('change', onInput);
  host.addEventListener('click', async (e) => {
    const lbtn = e.target.closest('[data-lex-act]');
    if (lbtn) {
      const picker = lbtn.closest('[data-lex-picker]');
      picker.querySelectorAll('input[type=checkbox]').forEach(cb => { cb.checked = lbtn.dataset.lexAct === 'all'; });
      picker.querySelectorAll('.set-lex-opt').forEach(lb => lb.classList.toggle('is-on', lb.querySelector('input')?.checked));
      onFieldChange(picker); return;
    }
    if (e.target.closest('#setSaveBtn')) { await setSave(); return; }
    if (e.target.closest('#setUndoBtn')) { if (!setHasUnsaved()) return; setResetUnsaved(); renderSettingsForm(host, SET_STATE.cfg); toast('已撤销未保存的修改'); return; }
    if (e.target.closest('#setDefBtn')) {
      if (!await uiConfirm('把所有字段恢复为默认值？恢复后需要点「保存」才会写入后端。', '恢复默认值', '恢复默认值')) return;
      const cfg = SET_STATE.cfg;
      for (const f of cfg.fields) {
        if (f.type === 'json') continue;
        SET_STATE.values[f.key] = Array.isArray(f.def) ? f.def.slice() : f.def;
        if (sameValue(SET_STATE.values[f.key], SET_STATE.baseline[f.key])) SET_STATE.dirty.delete(f.key); else SET_STATE.dirty.add(f.key);
      }
      SET_STATE.errors = {};
      renderSettingsForm(host, { ...cfg, pendingValues: SET_STATE.values });
      return;
    }
    if (e.target.closest('#setCommonBtn')) {
      SET_STATE.onlyCommon = !SET_STATE.onlyCommon;
      const b = host.querySelector('#setCommonBtn');
      if (b) { b.setAttribute('aria-pressed', SET_STATE.onlyCommon ? 'true' : 'false'); b.classList.toggle('ghost', !SET_STATE.onlyCommon); }
      refreshList();
    }
  });
  host.addEventListener('search', (e) => { if (e.target.id === 'setSearch') { SET_STATE.q = e.target.value || ''; refreshList(); } });
  host.addEventListener('input', (e) => { if (e.target.id === 'setSearch') { SET_STATE.q = e.target.value || ''; refreshList(); } });
}

/* ---------- 保存（由 setSave/按钮调用；失败保留输入） ---------- */
export async function setSave() {
  const cfg = SET_STATE.cfg;
  if (!cfg || SET_STATE.saving) return false;
  if (!SET_STATE.dirty.size) { toast('没有需要保存的修改'); return false; }
  let bad = 0;
  for (const key of SET_STATE.dirty) {
    const f = cfg.fieldMap[key]; const msg = validateField(f, SET_STATE.values[key]);
    if (msg) { SET_STATE.errors[key] = msg; bad += 1; } else delete SET_STATE.errors[key];
  }
  refreshList();
  const host = SET_STATE.host;
  if (bad) {
    toast(`有 ${bad} 项校验未通过，请按红色提示修改`, true);
    const first = host?.querySelector('.set-err:not(.hidden)');
    if (first) { first.scrollIntoView({ block: 'center', behavior: 'smooth' }); const ctl = first.closest('.set-field')?.querySelector('[data-set-key]'); if (ctl && ctl.focus) ctl.focus(); }
    return false;
  }
  const payload = {};
  for (const key of SET_STATE.dirty) payload[key] = SET_STATE.values[key];
  SET_STATE.saving = true;
  const btn = host?.querySelector('#setSaveBtn');
  const oldTxt = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = '保存中…'; }
  try {
    await cfg.onSave(payload, clone(SET_STATE.values));
    SET_STATE.baseline = clone(SET_STATE.values);
    SET_STATE.dirty = new Set();
    return true;
  } catch (e) {
    toast('保存失败：' + e.message, true);   // 不清空输入，便于修改后重试
    return false;
  } finally {
    SET_STATE.saving = false;
    if (btn && document.contains(btn)) { btn.disabled = !SET_STATE.dirty.size; btn.textContent = oldTxt || '保存修改'; }
  }
}

/* ---------- 对外渲染入口 ----------
 * cfg: { mode, scopeKey, title, groups:[{id,title,hint}], fields:[{key,group,label,hint,type,...}], values, defaults, onSave, commonKeys, note, saveLabel }
 */
export function renderSettingsForm(host, cfg) {
  if (!host || !cfg) return;
  const fieldMap = {};
  for (const f of cfg.fields) fieldMap[f.key] = f;
  const baseline = {}, values = {};
  for (const f of cfg.fields) {
    const cur = cfg.values && Object.prototype.hasOwnProperty.call(cfg.values, f.key) ? cfg.values[f.key] : f.def;
    baseline[f.key] = f.type === 'json' ? cur : (Array.isArray(cur) ? cur.slice() : cur);
    const pend = cfg.pendingValues && Object.prototype.hasOwnProperty.call(cfg.pendingValues, f.key) ? cfg.pendingValues[f.key] : cur;
    values[f.key] = f.type === 'json' ? cur : (Array.isArray(pend) ? pend.slice() : pend);
  }
  const scopeChanged = SET_STATE.scopeKey !== cfg.scopeKey || SET_STATE.mode !== cfg.mode;
  const baseCfg = { ...cfg, fieldMap }; delete baseCfg.pendingValues;   // 只保留服务端基线，避免把“恢复默认”的临时值带进下一次渲染
  SET_STATE.cfg = baseCfg;
  SET_STATE.host = host;
  if (scopeChanged) {           // 切群 / 切页作用域变化：未保存修改按回滚处理，不带到另一个群
    SET_STATE.q = ''; SET_STATE.onlyCommon = false; SET_STATE.errors = {}; SET_STATE.dirty = new Set();
  }
  SET_STATE.scopeKey = cfg.scopeKey; SET_STATE.mode = cfg.mode;
  SET_STATE.baseline = clone(baseline);
  SET_STATE.values = values;
  // 脏标记一律以「服务端基线」为准：pendingValues（恢复默认后）改过的项会立即显示“已修改”
  SET_STATE.dirty = new Set(cfg.fields.filter(f => f.type !== 'json' && !sameValue(values[f.key], baseline[f.key])).map(f => f.key));
  host.innerHTML = `<div class="set-toolbar">
      <div class="set-search"><span class="set-search-ic" aria-hidden="true">⌕</span>
        <input id="setSearch" type="search" autocomplete="off" value="${esc(SET_STATE.q)}" placeholder="搜索设置：中文名 / 字段名 / 说明" aria-label="搜索设置项"></div>
      ${cfg.commonKeys && cfg.commonKeys.length ? `<button class="btn small ghost" id="setCommonBtn" type="button" aria-pressed="${SET_STATE.onlyCommon ? 'true' : 'false'}">只看常用项</button>` : ''}
      <span class="muted small" id="setMatch"></span>
    </div>
    <div class="set-list" id="setList"></div>
    <div class="set-foot">
      <div class="set-foot-info">
        <span class="badge warn hidden" id="setDirtyCount">0</span>
        <span class="small set-dirty-info" id="setDirtyInfo">${esc(dirtySummary())}</span>
        <div class="set-progress" id="setProgress"></div>
        ${cfg.note ? `<span class="muted small">${esc(cfg.note)}</span>` : ''}
      </div>
      <div class="row" style="margin:0">
        <button class="btn ghost" id="setDefBtn" type="button">恢复默认值</button>
        <button class="btn ghost" id="setUndoBtn" type="button" disabled>撤销修改</button>
        <button class="btn" id="setSaveBtn" type="button" disabled>${esc(cfg.saveLabel || '保存修改')}</button>
      </div>
    </div>`;
  bindHost(host);
  refreshList();
  refreshDirtyUI();
}
