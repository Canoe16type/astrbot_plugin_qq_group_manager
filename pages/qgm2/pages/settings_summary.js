/* pages/settings_summary.js —— 设置总览页（全局设置 + 当前群设置，只读汇总）。
 * 作用域：global+group —— 上半部分为全局生效值（GET /settings），下半部分为当前群生效/覆盖值（GET /group/settings?group_id=）。
 * 数据真源：全局字段来自 GET /config/schema（_conf_schema.json 的 57 项，运行时字段为准）+ GET /settings 的真实返回值；
 *   本群字段来自 ../fieldsets.js 的 GROUP_FIELDS / GROUP_GROUPS（与 GROUP_SCHEMA 一一对应的 51 项）+ GET /group/settings。
 * 只读：本页不做任何保存（POST），修改入口通过「去修改」跳系统页（全局）或群设置页（当前群）。
 * 契约：export async function render(v, ctx)；ctx = { S, navigate, renderPage }。
 */
import { apiGet } from '../api.js';
import { $, esc, chipBar, pill, skeletonBlock, errorState, emptyState, jsonTree, valText, valChips } from '../ui.js';
import { S } from '../state.js';
import { scopeSection, groupScopeText } from '../scope.js';
import { GROUP_FIELDS, GROUP_GROUPS, GLOBAL_COMMON_KEYS, GLOBAL_GROUP_TITLES, enumLabel } from '../fieldsets.js';

/* 本群设置里的「常用项」（与全局常用项同一套筛选语义，仅用于“常用”过滤） */
const GROUP_COMMON_KEYS = new Set(['audit_enabled', 'dry_run', 'moderation_action', 'mute_minutes', 'keywords',
  'enabled_lexicons', 'whitelist', 'report_enabled', 'report_manual_review', 'evidence_enabled',
  'approval_notify_group', 'appeal_enabled', 'welcome_enabled']);

/* 页面级筛选条件（模块级保留：切页再回来仍保持搜索词与筛选，符合其它数据页习惯） */
const SS = { q: '', filter: 'all' };

/* 值比较：数组/对象按 JSON 语义比较，避免引用不同导致误判「已修改」 */
function sameVal(a, b) {
  if (a === b) return true;
  if (a === null || a === undefined || b === null || b === undefined) return (a ?? null) === (b ?? null);
  if (typeof a === 'object' || typeof b === 'object') {
    try { return JSON.stringify(a) === JSON.stringify(b); } catch (_) { return false; }
  }
  return String(a) === String(b);
}

/* ---------- 全局字段：schema（顺序/中文名/说明/默认值）+ /settings（真实存在的 key） ---------- */
function buildGlobal(settings, schema) {
  const src = settings && typeof settings === 'object' ? settings : {};
  const realKeys = new Set(Object.keys(src));
  const fields = [], sections = [], seen = new Set();
  const add = (key, meta, secId, title, hint) => {
    seen.add(key);
    const value = src[key];
    const hasDef = meta && Object.prototype.hasOwnProperty.call(meta, 'def');
    fields.push({
      scope: 'global', key, label: (meta && meta.label) || key, hint: (meta && meta.hint) || '', type: (meta && meta.type) || '', options: (meta && meta.options) || [],
      secId, secTitle: title, secHint: hint, value,
      def: hasDef ? meta.def : undefined, modified: hasDef ? !sameVal(value, meta.def) : false,
      common: GLOBAL_COMMON_KEYS.includes(key),
    });
  };
  // 先按 schema 顺序（与系统页一致），只收 /settings 真实返回的字段，避免伪造不存在的配置项
  for (const [gk, g] of Object.entries(schema && typeof schema === 'object' ? schema : {})) {
    const items = (g && g.items && typeof g.items === 'object') ? g.items : null;
    if (!items) continue;
    const secId = 'g_' + gk;
    const title = String(g.description || GLOBAL_GROUP_TITLES[gk] || gk);
    const hint = String(g.hint || '');
    let n = 0;
    for (const [key, d] of Object.entries(items)) {
      if (!d || typeof d !== 'object' || !realKeys.has(key)) continue;
      add(key, { label: String(d.description || key), hint: String(d.hint || ''), type: String(d.type || ''), options: Array.isArray(d.options) ? d.options.map(String) : [], def: d.default }, secId, title, hint);
      n += 1;
    }
    if (n) sections.push({ id: secId, title, hint, scope: 'global', jump: 'system' });
  }
  // 兜底：/config/schema 缺失或未覆盖的字段仍要摆出来（用 key 作中文名占位）
  const restTitle = '其它全局设置';
  let restN = 0;
  for (const key of realKeys) {
    if (seen.has(key)) continue;
    add(key, null, 'g_other', restTitle, '未在 /config/schema 中声明默认值的字段');
    restN += 1;
  }
  if (restN) sections.push({ id: 'g_other', title: restTitle, hint: '', scope: 'global', jump: 'system' });
  return { fields, sections };
}

/* ---------- 本群字段：GROUP_FIELDS（51 项）+ /group/settings（默认值与本群覆盖合并结果） ---------- */
function buildGroup(values, hasGroup) {
  const src = values && typeof values === 'object' ? values : {};
  const fields = [], sections = [];
  for (const g of GROUP_GROUPS) {
    const list = GROUP_FIELDS.filter(f => f.group === g.id);
    if (!list.length) continue;
    sections.push({ id: 's_' + g.id, title: g.title, hint: g.hint || '', scope: 'group', jump: 'groupsettings' });
    for (const f of list) {
      const value = hasGroup ? src[f.key] : undefined;
      // 后端返回的是「默认值 + 本群已存覆盖」的合并值，未给出覆盖清单，因此用「值 ≠ 默认值」判定本群覆盖
      const override = hasGroup ? !sameVal(value, f.def) : false;
      fields.push({
        scope: 'group', key: f.key, label: f.label, hint: f.hint || '', secId: 's_' + g.id,
        secTitle: g.title, secHint: g.hint || '', value, def: f.def, modified: override, override,
        common: GROUP_COMMON_KEYS.has(f.key),
      });
    }
  }
  return { fields, sections };
}

/* 搜索：中文字段名 / key / 说明 / 分组名，多关键词 AND */
function matchField(f, q, filter) {
  if (filter === 'global' && f.scope !== 'global') return false;
  if (filter === 'group' && f.scope !== 'group') return false;
  if (filter === 'common' && !f.common) return false;
  if (filter === 'modified' && !f.modified) return false;
  if (!q) return true;
  const hay = `${f.label} ${f.key} ${f.hint || ''} ${f.secTitle || ''}`.toLowerCase();
  return q.toLowerCase().split(/\s+/).filter(Boolean).every(t => hay.includes(t));
}

/* 作用域标签：全局 / 当前群覆盖 / 继承全局 */
function scopeTagHtml(f) {
  if (f.scope === 'global') return `<span class="scope-tag" data-tone="global" title="全局生效值（GET /settings），对所有群生效">全局</span>`;
  if (f.override) return `<span class="scope-tag" data-tone="group" title="本群已单独覆盖该字段（值不同于默认值）">当前群覆盖</span>`;
  return `<span class="scope-tag" data-tone="mixed" title="本群未单独覆盖，沿用默认/继承值">继承全局</span>`;
}

/* 当前值呈现：bool → 是/否；数组 → chips（>8 折叠）；对象 → 只读 jsonTree；其余 → 文本 */
function valueHtml(f) {
  const v = f.value;
  if (v === undefined && f.scope === 'group' && !S.groupId) return '<span class="muted small">（未选择当前群）</span>';
  if (typeof v === 'boolean') return `<span class="ss-bool ${v ? 'on' : 'off'}">${v ? '是' : '否'}</span>`;
  if (Array.isArray(v)) return valChips(v, 8);
  if (v && typeof v === 'object') return `<div class="ss-json">${jsonTree(v, { expand: 1, copy: false, title: f.key })}</div>`;
  if (v === null || v === undefined || v === '') return '<span class="muted small">（空）</span>';
  if (f.type === 'enum' || (Array.isArray(f.options) && f.options.length)) return `<span class="ss-text">${esc(enumLabel(f.key, v))}</span>`;
  return `<span class="ss-text mono">${esc(String(v))}</span>`;
}

/* 单行：中文名 + key + 作用域标签 + 状态标记 + 说明 + 当前值 + 「去修改」 */
function rowHtml(f) {
  const status = f.modified
    ? pill(f.scope === 'group' ? '本群覆盖' : '已修改', f.scope === 'group' ? 'group' : 'warn', { icon: '●' })
    : pill('默认', '', { icon: '○' });
  const common = f.common ? pill('常用', 'info', { icon: '★' }) : '';
  const goLabel = f.scope === 'global' ? '去系统页修改' : '去群设置修改';
  return `<div class="ss-row" data-scope="${esc(f.scope)}" data-key="${esc(f.key)}">
    <div class="ss-main">
      <div class="ss-head">
        <span class="ss-label">${esc(f.label)}</span>
        <code class="ss-key mono">${esc(f.key)}</code>
        ${scopeTagHtml(f)}${status}${common}
      </div>
      ${f.hint ? `<div class="ss-hint muted small">${esc(f.hint)}</div>` : ''}
      <div class="ss-val">${valueHtml(f)}</div>
    </div>
    <div class="ss-act"><button type="button" class="btn ghost small" data-jump="${esc(f.scope === 'global' ? 'system' : 'groupsettings')}" title="${esc(goLabel)}">去修改</button></div>
  </div>`;
}

/* ---------- 渲染：先骨架，再拉数据 ---------- */
export async function render(v, ctx) {
  const gid = S.groupId;
  v.innerHTML = `<div class="page-title"><h2>设置总览</h2><p>全局设置 + 当前群设置一览：只读汇总，逐项显示中文名 / 字段 key / 作用域 / 当前值；修改请点「去修改」跳转对应设置页</p></div>
    ${scopeSection('mixed', '全局 + 当前群', '设置总览', '全局 57 项（/settings）+ 本群 51 项（/group/settings）：只读汇总，不在此保存',
      `<div class="panel">${skeletonBlock(8)}</div>`)}`;
  let settings, schema, gs;
  try {
    const [a, b] = await Promise.all([
      apiGet('settings'),
      apiGet('config/schema').catch(() => ({ schema: null })),
    ]);
    settings = a; schema = b && b.schema;
    gs = gid ? await apiGet('group/settings', { group_id: gid }) : null;
  } catch (e) {
    v.innerHTML = `<div class="page-title"><h2>设置总览</h2><p>全局设置 + 当前群设置一览（只读汇总）</p></div>
      <div class="panel">${errorState(e.message || '加载设置失败', 'data-retry')}</div>`;
    $('#view [data-retry]')?.addEventListener('click', () => render(v, ctx));
    return;
  }
  const g = buildGlobal(settings && settings.settings, schema);
  const grp = buildGroup(gs && (gs.settings || gs.group_settings), !!gid);
  const all = [...g.fields, ...grp.fields];
  const secMap = Object.fromEntries([...g.sections, ...grp.sections].map(s => [s.id, s]));
  const storedCount = Number((gs && gs.stored_count) || 0);
  const gTotal = g.fields.length, sTotal = grp.fields.length;

  v.innerHTML = `<div class="page-title"><h2>设置总览</h2><p>全局设置 + 当前群设置一览：只读汇总，逐项显示中文名 / 字段 key / 作用域 / 当前值；修改请点「去修改」跳转对应设置页</p></div>
    ${scopeSection('mixed', '全局 + 当前群', '设置总览',
    `全局 ${gTotal} 项（GET /settings）+ 本群 ${sTotal} 项（GET /group/settings），共 ${all.length} 项；本页只读，不提供保存`,
    `<div class="panel ss-panel">
      <div class="ss-top">
        <div class="rec-sum">
          ${pill(`全局字段 ${gTotal} 项`, 'info', { icon: '◈' })}
          ${pill(gid ? `本群字段 ${sTotal} 项` : '本群：未选择当前群', gid ? 'group' : 'warn', { icon: '▣' })}
          ${pill(`本群显式覆盖 ${storedCount} 项`, storedCount ? 'ok' : '', { icon: '●' })}
          ${pill(`当前群：${groupScopeText()}`, 'group')}
        </div>
        <div class="ss-tools">
          <label class="ss-search"><span class="ss-search-ic" aria-hidden="true">⌕</span>
            <input id="ssQ" type="search" placeholder="搜索中文字段名 / 字段 key / 说明" value="${esc(SS.q)}" aria-label="搜索设置项">
          </label>
          <div class="ss-refresh"><button type="button" class="btn ghost small" id="ssReload">刷新数据</button></div>
        </div>
        <div id="ssFilter" class="ss-filter"></div>
        <div class="ss-stat muted small" id="ssStat"></div>
      </div>
      <div id="ssList" class="ss-list"></div>
    </div>`)}
    <div class="ss-foot muted small">说明：全局字段与默认值取自 /config/schema 与 /settings；本群字段取自 GROUP_SCHEMA 51 项（/group/settings 返回默认值与本群覆盖的合并结果，故以「值 ≠ 默认值」判断本群覆盖）。本页不会写入任何配置。</div>`;

  /* 列表 + 统计 + 筛选芯片（仅重绘内部容器，搜索框焦点不丢失） */
  function paint() {
    const list = $('#ssList'), stat = $('#ssStat'), filt = $('#ssFilter');
    if (!list) return;
    const shown = all.filter(f => matchField(f, SS.q, SS.filter));
    const modCount = all.filter(f => f.modified).length;
    const fq = SS.q;
    filt.innerHTML = chipBar([
      { id: 'all', label: '全部', count: all.length },
      { id: 'global', label: '全局设置', count: gTotal },
      { id: 'group', label: '本群设置', count: sTotal },
      { id: 'common', label: '常用', count: all.filter(f => f.common).length },
      { id: 'modified', label: '已修改', count: modCount },
    ], SS.filter, 'data-ss-filter', { ariaLabel: '设置总览筛选' });
    stat.textContent = `显示 ${shown.length} / 总 ${all.length}（全局 ${gTotal} · 本群 ${sTotal}）；已修改 ${modCount} 项${fq.trim() ? ` · 搜索「${fq.trim()}」` : ''}`;
    if (!all.length) {
      list.innerHTML = emptyState('暂无设置项', '后端未返回 /settings 与群设置字段，请检查服务状态', '<button class="btn small" type="button" data-retry>重试</button>');
      list.querySelector('[data-retry]')?.addEventListener('click', () => render(v, ctx));
      return;
    }
    if (!shown.length) {
      list.innerHTML = emptyState('没有匹配的设置项', fq.trim() ? `没有匹配「${fq.trim()}」的字段，试试清空搜索或切回「全部」` : '当前筛选下没有字段',
        '<button class="btn small ghost" type="button" data-ss-reset>清空搜索与筛选</button>');
      list.querySelector('[data-ss-reset]')?.addEventListener('click', () => {
        SS.q = ''; SS.filter = 'all';
        const inp = $('#ssQ'); if (inp) inp.value = '';
        paint();
      });
      return;
    }
    // 按区块分组（保持字段原始顺序；只输出有可见字段的区块）
    const bySec = new Map();
    for (const f of shown) {
      if (!bySec.has(f.secId)) bySec.set(f.secId, []);
      bySec.get(f.secId).push(f);
    }
    const order = [...g.sections, ...grp.sections].map(s => s.id).filter(id => bySec.has(id));
    list.innerHTML = order.map(id => {
      const s = secMap[id], rows = bySec.get(id);
      const isGroup = s && s.scope === 'group';
      const jumpBtn = `<button type="button" class="btn ghost small" data-jump="${esc((s && s.jump) || (isGroup ? 'groupsettings' : 'system'))}">去修改</button>`;
      return `<section class="ss-sec" data-scope="${esc((s && s.scope) || 'global')}">
        <div class="ss-sec-head">
          <span class="scope-tag" data-tone="${isGroup ? 'group' : 'global'}">${isGroup ? '当前群' : '全局'}</span>
          <b class="ss-sec-title">${esc((s && s.title) || id)}</b>
          <span class="muted small">${rows.length} 项${s && s.hint ? ' · ' + esc(s.hint) : ''}</span>
          <span class="ss-sec-act">${jumpBtn}</span>
        </div>
        <div class="ss-rows">${rows.map(rowHtml).join('')}</div>
      </section>`;
    }).join('');
  }

  paint();

  // 搜索（输入即过滤）+ 筛选芯片 + 刷新
  $('#ssQ')?.addEventListener('input', (e) => { SS.q = e.target.value || ''; paint(); });
  $('#ssFilter')?.addEventListener('click', (e) => {
    const b = e.target.closest('[data-ss-filter]'); if (!b) return;
    SS.filter = b.dataset.ssFilter || 'all'; paint();
  });
  $('#ssReload')?.addEventListener('click', () => render(v, ctx));
  // 「去修改」跳转：全局 → system，本群 → groupsettings（不改业务逻辑，只调用 ctx.navigate）
  // #view 容器跨页复用，委托只挂一次（存句柄），避免多次 render 叠加监听
  if (!v._ssJumpHandler) {
    v._ssJumpHandler = (e) => {
      if (S.page !== 'settings_summary') return;
      const b = e.target.closest('#ssList [data-jump], .ss-panel [data-jump]'); if (!b) return;
      const page = b.dataset.jump === 'groupsettings' ? 'groupsettings' : 'system';
      if (typeof ctx?.navigate === 'function') ctx.navigate(page);
    };
    v.addEventListener('click', v._ssJumpHandler);
  }
}
