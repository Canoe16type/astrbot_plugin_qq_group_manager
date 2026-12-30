/* templates.js —— 通知模板页逻辑片段（分类/变量/预览/保存/重置等 tpl* helpers 与双栏渲染），
 * 由 pages/templates.js 组装成页面，app.js 在切换机器人/群时复用 tplDirtyChoice/tplSave/tplResetUnsaved。
 * 依赖方向：state.js（S/TPL_STATE）→ ui.js → api.js → scope.js（applyScopeChrome）→ md.js → 本文件；
 * 不依赖 app.js，因此可被 app.js 与页面模块同时安全引用（无循环依赖）。
 * 作用域：混合作用域（全局默认 + 当前群覆盖），保存时必须显式二选一（本群覆盖 / 所有群生效）。
 */
import { apiGet, apiPost } from './api.js';
import { $, esc, toast, uiModal, uiConfirm, shortId, pill } from './ui.js';
import { S, TPL_STATE } from './state.js';
import { applyScopeChrome, activeGroupName } from './scope.js';
import { renderMarkdown } from './md.js';

/* ---------- 分类 / 文案常量 ---------- */
/* 所有模板固定展示的通用变量（不再按模板正文有无而随机只显示 1 个或 7 个） */
const TPL_COMMON_VAR_EN = ['user', 'username', 'at', 'bot_name', 'avatar', 'group', 'rule', 'reason', 'duration', 'duration_text', 'action', 'count', 'days', 'error', 'operator', 'date', 'time', 'summary'];

export const TPL_CATS = [
  { id: 'join', label: '入群与退群', icon: '✦' },
  { id: 'approval', label: '入群审批', icon: '⌁' },
  { id: 'mod', label: '内容审核', icon: '◇' },
  { id: 'punish', label: '处罚与操作', icon: '◎' },
  { id: 'appeal', label: '申诉复核', icon: '▤' },
  { id: 'query', label: '查询与汇报', icon: '≡' },
  { id: 'system', label: '系统与机器人', icon: '⚙' },
];
// 后端 category（中文）→ 7 组人类可读分类；缺失/未命中时再按 key/name 关键词兜底
const TPL_CAT_MAP = {
  '成员事件': 'join', '成员入群': 'join', '入群': 'join', '退群': 'join', '欢迎': 'join', '入群与退群': 'join',
  '审核': 'mod', '内容审核': 'mod',
  '禁言': 'punish', '撤回': 'punish', '踢人': 'punish', '处罚': 'punish', '处罚与操作': 'punish',
  '审批': 'approval', '入群审批': 'approval',
  '申诉': 'appeal', '申诉复核': 'appeal',
  '记录查询': 'query', '定时汇报': 'query', '查询': 'query', '查询与汇报': 'query',
  '机器人入群': 'system', '系统': 'system', '通用': 'system', '系统与机器人': 'system',
};
const TPL_CAT_RULES = [
  ['approval', /(approv|审批|申请|join_request|verif)/],
  ['appeal', /(appeal|申诉|复核)/],
  ['punish', /(punish|mute|ban|kick|recall|禁言|撤回|踢人|处罚)/],
  ['join', /(welcome|leave|rejoin|入群|退群|欢迎|再入)/],
  ['query', /(record|report|summary|daily|查询|记录|汇报|日报|汇总)/],
  ['mod', /(^|_|\b)(mod|audit|semantic|keyword|verdict|lexicon)(_|\b)|审核|判定|违规|词库|举报/],
  ['system', /(bot|system|config|error|admin|help|intro|系统|机器|设置|帮助|登记|权限)/],
];
export const TPL_TYPE_LABEL = { text: '纯文本', markdown: '带格式(Markdown)', image: '图片' };
export const TPL_TYPE_SHORT = { text: '纯文本', markdown: 'Markdown', image: '图片' };
export const TPL_SCOPE_LABEL = { builtin: '内置默认', global: '所有群生效', group: '仅本群生效' };
export const TPL_SCOPE_SHORT = { builtin: '内置', global: '全局自定义', group: '本群自定义' };
// 预览示例值：按变量名（英文键 + 中文标签）关键词映射，仅用于前端预览，不会发给真实群
const TPL_SAMPLE_RULES = [
  [/avatar|头像/, '🖼'],
  [/username|昵称|成员昵称/, '小明'],
  [/^at\b|@成员/, '@小明'],
  [/bot_name|机器人/, '示例机器人'],
  [/group|群名/, '示例群'],
  [/admins|管理员/, '管理员A、管理员B'],
  [/names|成员列表|list|列表|表格|table/, '小明、小红'],
  [/rule|规则/, '群规'],
  [/unmute|解除禁言/, '已解除禁言'],
  [/duration_text|时长文本|duration|时长/, '10 分钟'],
  [/punish|处罚/, '禁言 10 分钟'],
  [/reason_line|原因行/, '原因：刷屏'],
  [/reason|原因/, '刷屏'],
  [/action|动作/, '禁言'],
  [/severity_label|严重度标签/, '高'],
  [/severity|严重度/, 'high'],
  [/basis_detail|判定依据/, '命中关键词'],
  [/verdict|判定/, '违规'],
  [/category_public|公开类别/, '违规'],
  [/category|类别/, '违规'],
  [/method|方式/, '关键词'],
  [/strategy|策略/, '关键词'],
  [/operator|操作人/, '管理员'],
  [/mentions|提醒对象/, '小明'],
  [/muted_count|禁言人数/, '3'],
  [/pending_count|待审数量/, '3'],
  [/join_count|入群次数/, '3'],
  [/leave_count|退群次数/, '3'],
  [/leave_today|今日退群/, '3'],
  [/count|次数/, '3'],
  [/days|天数/, '7'],
  [/max|最大数量/, '10'],
  [/next|下次处理/, '10 分钟后'],
  [/id\b|编号/, '1024'],
  [/coverage|覆盖范围/, '全部群'],
  [/error|错误/, '网络异常'],
  [/date|日期/, '2026-01-01'],
  [/time|时间/, '12:00'],
  [/summary|摘要/, '示例摘要'],
  [/detail|详情/, '示例详情'],
  [/short|简短/, '简短信息'],
  [/extra|附加/, '附加信息'],
  [/member|成员/, '小明'],
];

/* ---------- 数据归一化与读取 ---------- */
export function tplCategoryOf(row) {
  const r = row && typeof row === 'object' ? row : {};
  const raw = String(r.category || r.category_label || '').trim();
  if (raw) {
    if (TPL_CAT_MAP[raw]) return TPL_CAT_MAP[raw];
    for (const cn of Object.keys(TPL_CAT_MAP)) { if (raw.indexOf(cn) >= 0) return TPL_CAT_MAP[cn]; }
  }
  const hay = [r.key, r.name, r.title, r.description, r.hint].filter(Boolean).join(' ').toLowerCase();
  for (let i = 0; i < TPL_CAT_RULES.length; i++) {
    if (TPL_CAT_RULES[i][1].test(hay)) return TPL_CAT_RULES[i][0];
  }
  return 'system';
}
export function tplCatLabel(id) {
  const c = TPL_CATS.find(x => x.id === id);
  return c ? c.label : '系统与机器人';
}
/* 后端模板对象 → 页面内部统一结构（未知 type/scope 一律收敛到安全默认值） */
export function tplNormalize(raw) {
  const row = raw && typeof raw === 'object' ? raw : {};
  const type = String(row.type || 'text').toLowerCase();
  const scopeRaw = String(row.scope || '').toLowerCase();
  const scope = ['builtin', 'global', 'group'].indexOf(scopeRaw) >= 0 ? scopeRaw : (row.overridden ? 'group' : 'builtin');
  return {
    key: String(row.key || ''),
    name: String(row.name || row.title || ''),
    description: String(row.description || ''),
    hint: String(row.hint || ''),
    type: ['text', 'markdown', 'image'].indexOf(type) >= 0 ? type : 'text',
    content: String(row.content == null ? '' : row.content),
    scope,
    overridden: !!row.overridden,
    image: row.image && typeof row.image === 'object' ? row.image : null,
    variables: Array.isArray(row.variables) ? row.variables.slice() : [],
    variables_en: Array.isArray(row.variables_en) ? row.variables_en.slice() : [],
    categoryRaw: String(row.category || ''),
    _cat: tplCategoryOf(row),
  };
}
export function tplRow() { return TPL_STATE.list.find(t => t.key === TPL_STATE.key) || null; }
export function tplVisibleRows() {
  const q = String(TPL_STATE.q || '').trim().toLowerCase();
  return TPL_STATE.list.filter(t => {
    if (TPL_STATE.cat !== 'all' && t._cat !== TPL_STATE.cat) return false;
    if (!q) return true;
    const hay = [t.name, t.description, t.hint, t.key, t.content, tplCatLabel(t._cat)].join(' ').toLowerCase();
    return hay.indexOf(q) >= 0;
  });
}
export function tplDefaultKey() {
  const visible = tplVisibleRows();
  const first = visible[0] || TPL_STATE.list[0];
  return first ? first.key : '';
}
export function tplGroupName() {
  const g = (S.groups || []).find(x => x.group_id === S.groupId);
  if (!g) return '当前群';
  return String(g.alias || g.remote_name || shortId(g.raw_group_id || g.group_id) || '当前群');
}
export function tplDisplayName(t) {
  if (!t) return '通知模板';
  const n = String(t.name || t.title || '').trim();
  if (n) return n;
  const d = String(t.description || '').replace(/（Markdown）/g, '').trim();
  if (d) {
    const parts = d.split(' · ');
    const tail = (parts[parts.length - 1] || d).trim();
    if (tail) return tail;
  }
  return tplCatLabel(t._cat) + '通知文案';
}
export function tplDesc(row, name) {
  const raw = String(row.description || '').trim();
  if (raw && raw.replace(/（Markdown）/g, '').trim() !== name) return raw;
  const hint = String(row.hint || '').trim();
  if (hint && !/^变量：无/.test(hint)) return hint;
  return tplCatLabel(row._cat) + '类通知，保存前可先预览群聊里的发送效果。';
}
/* 保存作用域说明文案（本群覆盖 / 所有群生效，随当前是否选群变化） */
export function tplScopeNote(scope) {
  const gid = S.groupId || '';
  if (scope === 'global') {
    return gid
      ? '保存后所有群都使用这份内容；本群已有的单独覆盖会被忽略，可随时改回“仅本群生效”。'
      : '未选择具体群，将保存为所有群生效。';
  }
  return gid
    ? '保存后只影响「' + tplGroupName() + '」，其他群继续使用全局或内置默认。'
    : '请先在上方选择当前群，才能保存为“仅本群生效”。';
}
export function tplTokens(text) {
  const out = [];
  String(text == null ? '' : text).replace(/\{([^{}\s]+)\}/g, (m, name) => { out.push(name); return m; });
  return out;
}
// 当前模板实际用到的变量：优先 variables / variables_en，其次正文占位符，最后取 variable_map 前 7 个
export function tplVarsFor(row) {
  const map = (TPL_STATE.vmap && typeof TPL_STATE.vmap === 'object') ? TPL_STATE.vmap : {};
  const cnToEn = {};
  Object.keys(map).forEach(en => {
    const cn = String(map[en] || '');
    if (cn && !cnToEn[cn]) cnToEn[cn] = en;
  });
  const out = [];
  const seenCn = {};
  const seenEn = {};
  const push = (token) => {
    const raw = String(token == null ? '' : token).trim().replace(/^\{+|\}+$/g, '');
    if (!raw) return;
    let en = '';
    let cn = raw;
    let known = false;
    if (Object.prototype.hasOwnProperty.call(map, raw)) { en = raw; cn = String(map[raw] || raw); known = true; }
    else if (cnToEn[raw]) { en = cnToEn[raw]; cn = raw; known = true; }
    if (!known) return; // 只认后端变量表里的名字，避免把正文里的花括号当变量
    if (seenCn[cn] || (en && seenEn[en])) return;
    seenCn[cn] = true;
    if (en) seenEn[en] = true;
    out.push({ en, cn });
  };
  (row && row.variables ? row.variables : []).forEach(push);
  (row && row.variables_en ? row.variables_en : []).forEach(push);
  tplTokens(row && row.content).forEach(push);
  return out.slice(0, 24);
}
export function tplSampleFor(...names) {
  const s = names.filter(Boolean).join(' ').toLowerCase();
  for (let i = 0; i < TPL_SAMPLE_RULES.length; i++) {
    if (TPL_SAMPLE_RULES[i][0].test(s)) return TPL_SAMPLE_RULES[i][1];
  }
  return '示例';
}
export function tplSampleVars(content, row) {
  const out = {};
  const put = (name, value) => {
    const k = String(name == null ? '' : name).trim().replace(/^\{+|\}+$/g, '');
    if (k && !Object.prototype.hasOwnProperty.call(out, k)) out[k] = value;
  };
  tplVarsFor(row).forEach(v => {
    const sample = tplSampleFor(v.en, v.cn);
    put(v.en, sample);
    put(v.cn, sample);
  });
  tplTokens(content).forEach(tok => {
    if (!Object.prototype.hasOwnProperty.call(out, tok)) put(tok, tplSampleFor(tok));
  });
  // 兜底：把后端 variable_map 中所有已知变量都生成示例值（即使正文/预览文本已经渲染过、不含 {变量}）
  const vmapAll = (TPL_STATE.vmap && typeof TPL_STATE.vmap === 'object') ? TPL_STATE.vmap : {};
  Object.entries(vmapAll).forEach(([en, cn]) => {
    const sample = tplSampleFor(en, cn);
    put(en, sample); put(cn, sample);
  });
  return out;
}
/* 本地示例值渲染（预览接口不可用时的降级路径） */
export function tplLocalRender(content, vars) {
  let text = String(content == null ? '' : content);
  Object.keys(vars || {}).forEach(k => {
    if (!k) return;
    text = text.split('{' + k + '}').join(String(vars[k] == null ? '' : vars[k]));
  });
  return text;
}

/* ---------- 未保存修改的三选一弹窗与重置 ---------- */
export function tplSyncShell() {
  const shell = $('#tplShell');
  if (shell) shell.dataset.mobileDetail = TPL_STATE.mobileDetail ? '1' : '0';
}
export function tplResetUnsaved() {
  // 丢弃未保存修改：列表里仍保留上次保存的内容，后续渲染自然回到已保存状态
  TPL_STATE.dirty = false;
  TPL_STATE.snap = null;
  const badge = $('#tplDirtyBadge'); if (badge) badge.classList.add('hidden');
  const btn = $('#tplSave'); if (btn) btn.classList.remove('is-dirty');
}
/* 切模板 / 切机器人 / 切群时的三选一：
 * 返回 'discard'（放弃并切换）/ 'cancel'（留在当前）/ 'extra'（保存并切换）/ 'ok' */
export async function tplDirtyChoice(action) {
  if (!TPL_STATE.dirty) return 'discard';
  // 三选一：留在当前=保留未保存内容；放弃并切换=丢弃修改并继续；保存并切换=保存成功后再继续
  return await uiModal({
    title: '未保存的修改',
    message: '当前模板有未保存的修改。\n“留在当前”会保留这些修改；\n“放弃并切换”会丢弃修改并继续' + action + '；\n“保存并切换”会先保存当前模板，成功后再' + action + '。',
    okText: '放弃并切换', cancelText: '留在当前', extraText: '保存并切换', okClass: 'danger'
  });
}

/* ---------- 左栏：搜索 + 7 组分类 + 内部滚动列表 ---------- */
export function renderTplSide() {
  const host = $('#tplSide');
  if (!host) return;
  host.innerHTML = `<div class="tpl-side-head">
      <div class="tpl-search">
        <span class="tpl-search-ic" aria-hidden="true">⌕</span>
        <input id="tplSearch" type="search" autocomplete="off" value="${esc(TPL_STATE.q)}" placeholder="搜你想改的话，例如：欢迎 / 违规 / 申诉" aria-label="搜索通知模板">
      </div>
      <div class="tpl-chips" id="tplChips" role="tablist" aria-label="模板分类"></div>
    </div>
    <div class="tpl-list" id="tplList"></div>
    <div class="tpl-side-foot muted small" id="tplSideFoot"></div>`;
  const input = host.querySelector('#tplSearch');
  if (input) input.addEventListener('input', () => { TPL_STATE.q = input.value; tplApplyFilter(); });
  host.onclick = tplSideClick;
  renderTplChips();
  renderTplList();
}
export function renderTplChips() {
  const host = $('#tplChips');
  if (!host) return;
  const counts = {};
  TPL_STATE.list.forEach(t => { counts[t._cat] = (counts[t._cat] || 0) + 1; });
  const chips = TPL_CATS.map(c => {
    const on = TPL_STATE.cat === c.id;
    return `<button type="button" class="tpl-chip${on ? ' active' : ''}" data-tpl-cat="${c.id}" role="tab" aria-selected="${on ? 'true' : 'false'}" title="${esc(c.label)}（${counts[c.id] || 0} 个）"><span class="tpl-chip-ic" aria-hidden="true">${c.icon}</span><span class="tpl-chip-t">${esc(c.label)}</span><span class="tpl-chip-n">${counts[c.id] || 0}</span></button>`;
  });
  const allOn = TPL_STATE.cat === 'all';
  chips.push(`<button type="button" class="tpl-chip tpl-chip-all${allOn ? ' active' : ''}" data-tpl-cat="all" role="tab" aria-selected="${allOn ? 'true' : 'false'}"><span class="tpl-chip-t">全部模板</span><span class="tpl-chip-n">${TPL_STATE.list.length}</span></button>`);
  host.innerHTML = chips.join('');
}
export function renderTplList() {
  const host = $('#tplList');
  if (!host) return;
  const foot = $('#tplSideFoot');
  if (TPL_STATE.loading) {
    host.innerHTML = `<div class="tpl-skel" aria-hidden="true">${'<span></span>'.repeat(8)}</div>`;
    if (foot) foot.textContent = '正在加载模板…';
    return;
  }
  if (TPL_STATE.error) {
    host.innerHTML = `<div class="empty tpl-empty">模板加载失败：${esc(TPL_STATE.error)}<div class="row" style="justify-content:center;margin:10px 0 0"><button type="button" class="btn small" id="tplRetry">重试</button></div></div>`;
    if (foot) foot.textContent = '';
    return;
  }
  if (!TPL_STATE.list.length) {
    host.innerHTML = '<div class="empty tpl-empty">后端没有返回模板列表。</div>';
    if (foot) foot.textContent = '';
    return;
  }
  const rows = tplVisibleRows();
  if (!rows.length) {
    host.innerHTML = `<div class="empty tpl-empty">没有匹配的模板。
      <div class="row" style="justify-content:center;margin:10px 0 0">
        ${TPL_STATE.cat !== 'all' ? '<button type="button" class="btn small ghost" data-tpl-cat="all">查看全部分类</button>' : ''}
        ${TPL_STATE.q ? '<button type="button" class="btn small ghost" id="tplClearQ">清空搜索</button>' : ''}
      </div></div>`;
    if (foot) foot.textContent = TPL_STATE.q ? ('搜索：' + TPL_STATE.q) : ('分类：' + tplCatLabel(TPL_STATE.cat));
    return;
  }
  host.innerHTML = rows.map(t => {
    const on = t.key === TPL_STATE.key;
    const custom = t.scope === 'group' || t.scope === 'global' || t.overridden;
    const dotTitle = t.scope === 'global' ? '全局已自定义' : ((t.scope === 'group' || t.overridden) ? '本群已自定义' : '');
    return `<button type="button" class="tpl-item${on ? ' active' : ''}" data-tpl-key="${esc(t.key)}" aria-current="${on ? 'true' : 'false'}">
      <span class="tpl-item-main">
        <span class="tpl-item-name">${esc(tplDisplayName(t))}</span>
        <span class="tpl-item-sub">${esc(TPL_SCOPE_SHORT[t.scope] || '内置')} · ${esc(TPL_TYPE_SHORT[t.type] || '纯文本')}</span>
      </span>
      <span class="tpl-item-tail">${custom ? `<span class="tpl-dot${t.scope === 'global' ? ' global' : ''}" title="${esc(dotTitle)}" aria-label="${esc(dotTitle)}"></span>` : ''}</span>
    </button>`;
  }).join('');
  if (foot) foot.textContent = '显示 ' + rows.length + ' / ' + TPL_STATE.list.length + ' 个模板';
}
/* 左栏点击委托：分类切换 / 清空搜索 / 重试 / 选中模板 */
export function tplSideClick(e) {
  const t = e.target;
  if (!t || !t.closest) return;
  const catBtn = t.closest('[data-tpl-cat]');
  if (catBtn) {
    TPL_STATE.cat = catBtn.getAttribute('data-tpl-cat') || 'join';
    renderTplChips();
    tplApplyFilter();
    return;
  }
  if (t.closest('#tplClearQ')) {
    TPL_STATE.q = '';
    const i = $('#tplSearch');
    if (i) { i.value = ''; i.focus(); }
    tplApplyFilter();
    return;
  }
  if (t.closest('#tplRetry')) { tplFetch(); return; }
  const item = t.closest('[data-tpl-key]');
  if (item) tplSelect(item.getAttribute('data-tpl-key'));
}
export function tplMarkActive() {
  document.querySelectorAll('#tplList .tpl-item').forEach(el => {
    const on = el.getAttribute('data-tpl-key') === TPL_STATE.key;
    el.classList.toggle('active', on);
    el.setAttribute('aria-current', on ? 'true' : 'false');
  });
}
// 筛选条件变化后同步选中项与右栏：空结果清空右栏；当前项仍在可见列表则保持选中；
// 当前项被筛掉时：有未保存修改则保留原选中与右栏编辑内容（不打断编辑），否则自动选可见首项。
export function tplSyncFilterSelection() {
  if (TPL_STATE.loading || TPL_STATE.error) return false;
  const rows = tplVisibleRows();
  if (!rows.length) {
    if (TPL_STATE.key) {
      if (TPL_STATE.dirty) tplResetUnsaved();
      TPL_STATE.key = '';
      TPL_STATE.dirty = false;
      TPL_STATE.snap = null;
      TPL_STATE.previewText = '';
      TPL_STATE.previewNote = '';
      TPL_STATE.previewKey = '';
      TPL_STATE.showRaw = false;
      TPL_STATE.adv = false;
      return true;
    }
    return false;
  }
  if (TPL_STATE.key && rows.some(t => t.key === TPL_STATE.key)) return false;
  if (TPL_STATE.dirty) return false;
  TPL_STATE.key = rows[0].key;
  TPL_STATE.dirty = false;
  TPL_STATE.previewText = '';
  TPL_STATE.previewNote = '';
  TPL_STATE.previewKey = '';
  TPL_STATE.showRaw = false;
  TPL_STATE.adv = false;
  return true;
}
export function tplApplyFilter() {
  const changed = tplSyncFilterSelection();
  renderTplList();
  if (changed) {
    renderTplMain();
    if (!TPL_STATE.error && tplRow()) scheduleTplPreview(0);
  }
}

/* 选中一个模板：有未保存修改时先走三选一（留在当前 / 放弃并切换 / 保存并切换） */
export async function tplSelect(key) {
  if (!key) return;
  if (key === TPL_STATE.key) { TPL_STATE.mobileDetail = true; tplSyncShell(); return; }
  const choice = await tplDirtyChoice('切换模板');
  if (choice === 'cancel') return; // 留在当前并保留未保存修改
  if (choice === 'extra') {
    const okSaved = await tplSave();
    if (!okSaved) return;
    // 保存成功后 tplFetch 已刷新列表；直接切到目标模板
  } else {
    tplResetUnsaved();
  }
  TPL_STATE.key = key;
  TPL_STATE.dirty = false;
  TPL_STATE.previewText = '';
  TPL_STATE.previewNote = '';
  TPL_STATE.previewKey = '';
  TPL_STATE.showRaw = false;
  TPL_STATE.adv = false;
  TPL_STATE.mobileDetail = true;
  tplMarkActive();
  renderTplMain();
  scheduleTplPreview(0);
}

/* ---------- 右栏：标题信息 + 编辑器 + 预览 + 高级信息 ---------- */
/* 图片模板预览：HTML 用 sandbox iframe（srcdoc，脚本禁用）安全渲染；URL 直接 img；本地路径给出占位说明。 */
export function tplImagePreviewHtml(image, vars = {}) {
  const img = (image && typeof image === 'object') ? image : {};
  const src = ['url', 'local', 'html'].indexOf(String(img.source || 'url')) >= 0 ? String(img.source || 'url') : 'url';
  const w = Number(img.width) > 0 ? Math.min(4096, Math.trunc(Number(img.width))) : 0;
  const h = Number(img.height) > 0 ? Math.min(4096, Math.trunc(Number(img.height))) : 0;
  const size = (defW, defH) => `width:${w || defW}px;height:${h || defH}px;max-width:100%`;
  if (src === 'html') {
    const rawHtml = String(img.html || '').trim();
    if (!rawHtml) return '<div class="tpl-media-empty">尚未填写 HTML 内容，填写后这里会显示 HTML 图片预览</div>';
    const html = tplLocalRender(rawHtml, vars || {});
    return `<div class="tpl-media"><iframe class="tpl-html-frame" sandbox="" referrerpolicy="no-referrer" title="HTML 图片预览" srcdoc="${esc(html)}" style="${size(240, 160)}"></iframe><span class="muted small">HTML 图片预览（示例变量已替换；脚本已禁用）</span></div>`;
  }
  if (src === 'url') {
    const url = String(img.url || '').trim();
    if (!/^https?:\/\//i.test(url)) return `<div class="tpl-media-empty">${url ? '图片链接需要以 http(s):// 开头' : '尚未填写图片链接'}</div>`;
    return `<div class="tpl-media"><img class="tpl-img-preview" src="${esc(url)}" alt="图片模板预览" style="${size(240, 160)};object-fit:cover" onerror="this.style.display='none';this.nextElementSibling.style.display='block'"><span class="tpl-media-empty" style="display:none">图片加载失败，请检查链接是否可访问</span></div>`;
  }
  const path = String(img.path || '').trim();
  return `<div class="tpl-media-empty">本地图片：${path ? esc(path) : '尚未填写路径'}（保存后由 QQ 官方模板发送，此处不内联读取）</div>`;
}

export function renderTplMain() {
  const host = $('#tplMain');
  if (!host) return;
  tplSyncShell();
  if (TPL_STATE.loading && !TPL_STATE.list.length) {
    host.innerHTML = '<div class="empty tpl-empty-main">正在加载模板…</div>';
    return;
  }
  if (TPL_STATE.error && !TPL_STATE.list.length) {
    host.innerHTML = `<div class="tpl-error"><h3>模板加载失败</h3><p class="muted">${esc(TPL_STATE.error)}</p><div class="row" style="justify-content:center"><button type="button" class="btn" id="tplRetry2">重试</button></div></div>`;
    const rb = $('#tplRetry2');
    if (rb) rb.addEventListener('click', tplFetch);
    return;
  }
  const row = tplRow();
  if (!row) {
    const noMatch = !TPL_STATE.loading && !TPL_STATE.error && TPL_STATE.list.length && !tplVisibleRows().length;
    host.innerHTML = `<div class="tpl-empty-main"><div class="empty">${noMatch ? '当前筛选没有匹配的模板，请在左侧调整分类或搜索关键词。' : '在左侧选一个模板，就能在这里修改内容并查看预览。'}</div></div>`;
    return;
  }
  const scopeVal = row.scope === 'global' ? 'global' : 'group';
  const img = (row.image && typeof row.image === 'object') ? row.image : {};
  const imgSource = ['url', 'local', 'html'].indexOf(String(img.source || 'url')) >= 0 ? String(img.source || 'url') : 'url';
  const vars = tplVarsFor(row);
  const ownVars = vars.length;
  const vmapAll = (TPL_STATE.vmap && typeof TPL_STATE.vmap === 'object') ? TPL_STATE.vmap : {};
  const commonVars = TPL_COMMON_VAR_EN.map(en => ({ en, cn: String(vmapAll[en] || en) })).filter(v => v.cn);
  const name = tplDisplayName(row);
  const desc = tplDesc(row, name);
  const useStored = TPL_STATE.previewKey === row.key && TPL_STATE.previewText;
  const initialText = useStored ? TPL_STATE.previewText : tplLocalRender(row.content, tplSampleVars(row.content, row));
  const scopeNote = tplScopeNote(scopeVal);
  const vmapTotal = Object.keys(TPL_STATE.vmap || {}).length;
  const scopeBadge = row.scope === 'group' ? 'ok' : (row.scope === 'global' ? 'warn' : '');
  // 作用域二分：当前生效层级（只读展示，来自后端 scope 字段）+ 保存覆盖方式（二选一）
  const scopeNowLabel = TPL_SCOPE_LABEL[row.scope] || '内置默认';
  const scopeNowTone = row.scope === 'group' ? 'group' : (row.scope === 'global' ? 'global' : 'builtin');
  const scopeNowDesc = row.scope === 'group'
    ? '本群已覆盖：只影响当前群，其他群继续使用上一级默认'
    : (row.scope === 'global' ? '全局自定义：所有群共用这份内容，本群没有单独覆盖' : '内置默认：全局与本群都未自定义，所有群共用内置文案');
  const scopeGroupLabel = S.groupId ? activeGroupName() : '当前群';
  host.innerHTML = `<div class="tpl-head">
      <button type="button" class="btn ghost small tpl-back" id="tplBack">← 返回模板列表</button>
      <div class="tpl-head-txt">
        <div class="tpl-head-line">
          <h3 class="tpl-name">${esc(name)}</h3>
          ${pill(TPL_TYPE_LABEL[row.type] || '纯文本', 'info', { icon: row.type === 'markdown' ? '✎' : (row.type === 'image' ? '▣' : 'A'), dot: false })}
          ${pill(TPL_SCOPE_LABEL[row.scope] || '内置默认', scopeBadge === 'ok' ? 'ok' : (scopeBadge === 'warn' ? 'warn' : 'info'), { icon: '◈' })}
          <span class="pill warn tpl-dirty hidden" id="tplDirtyBadge"><span class="pdot" aria-hidden="true"></span><span class="pic" aria-hidden="true">!</span><span class="pt">未保存修改</span></span>
        </div>
        <p class="tpl-desc">${esc(desc)}</p>
      </div>
    </div>
    <div class="tpl-body">
      <div class="tpl-grid">
        <section class="tpl-col tpl-edit" aria-label="模板编辑">
          <!-- 作用域二分条：上行=当前生效层级（只读），下行=保存覆盖方式（仅本群覆盖 / 所有群生效，二选一必须醒目） -->
          <div class="tpl-scope-bar" id="tplScopeBar" data-mode="${scopeVal}" data-now="${scopeNowTone}">
            <div class="tpl-scope-now">
              <span class="scope-tag" data-tone="${scopeNowTone}">当前生效 · ${esc(scopeNowLabel)}</span>
              <span class="tpl-scope-nowtxt">${esc(scopeNowDesc)}</span>
            </div>
            <div class="tpl-fields">
              <label class="field"><span>模板类型</span>
                <select id="tplType">${['text', 'markdown', 'image'].map(t => `<option value="${t}"${t === row.type ? ' selected' : ''}>${esc(TPL_TYPE_LABEL[t])}</option>`).join('')}</select>
              </label>
              <label class="field tpl-scope-pick"><span>保存覆盖方式（二选一）</span>
                <select id="tplScope">
                  <option value="group"${scopeVal === 'group' ? ' selected' : ''}>本群覆盖 · 仅影响「${esc(scopeGroupLabel)}」</option>
                  <option value="global"${scopeVal === 'global' ? ' selected' : ''}>全局默认 · 所有群生效（覆盖全部群）</option>
                </select>
              </label>
            </div>
          </div>
          <p class="tpl-note${scopeVal === 'global' ? ' global' : ''}" id="tplScopeNote">${esc(scopeNote)}</p>
          <div class="tpl-image-cfg${row.type === 'image' ? '' : ' hidden'}" id="tplImageCfg">
            <p class="muted small">图片配置（模板保存时会随 image 字段一起提交，已有 image_json 会保留）</p>
            <div class="tpl-fields">
              <label class="field"><span>图片来源</span>
                <select id="tplImageSource">
                  <option value="url"${imgSource === 'url' ? ' selected' : ''}>图片链接（URL）</option>
                  <option value="local"${imgSource === 'local' ? ' selected' : ''}>本地图片路径</option>
                  <option value="html"${imgSource === 'html' ? ' selected' : ''}>HTML 内容</option>
                </select>
              </label>
              <label class="field" id="tplImageUrlField"><span>图片链接</span><input id="tplImageUrl" type="text" value="${esc(img.url || '')}" placeholder="https://example.com/image.png"></label>
            </div>
            <label class="field" id="tplImagePathField"><span>本地图片路径</span><input id="tplImagePath" type="text" value="${esc(img.path || '')}" placeholder="相对插件数据目录的图片路径"></label>
            <label class="field" id="tplImageHtmlField"><span>HTML 内容</span><textarea id="tplImageHtml" rows="3" spellcheck="false">${esc(img.html || '')}</textarea></label>
            <div class="row">
              <label class="field"><span>宽度（可选）</span><input id="tplImageWidth" type="number" min="0" max="4096" value="${esc(img.width || 0)}"></label>
              <label class="field"><span>高度（可选）</span><input id="tplImageHeight" type="number" min="0" max="4096" value="${esc(img.height || 0)}"></label>
            </div>
            <p class="muted small">图片模板保存需要有效的图片链接/路径/HTML；当前配置不完整时会由后端校验提示。</p>
          </div>
          <div class="field tpl-content">
            <label for="tplContent">模板内容</label>
            <textarea id="tplContent" class="mono" rows="10" spellcheck="false" placeholder="写给群成员看的通知内容，可点击下方变量插入">${esc(row.content)}</textarea>
            <div class="tpl-content-foot">
              <span class="muted small">${row.type === 'image' ? '图片模板：正文作为图片说明文案，图片配置可在上方编辑。' : ''}</span>
              <span class="muted small" id="tplCount">${row.content.length} 字</span>
            </div>
          </div>
          <div class="tpl-vars">
            <span class="tpl-vars-title">当前模板用到的变量（${ownVars}）</span>
            <div class="tpl-var-chips" id="tplVarChips">${vars.length
              ? vars.map(v => `<button type="button" class="var-chip" data-var="${esc(v.cn)}" title="插入 {${esc(v.cn)}}${v.en && v.en !== v.cn ? ' · 英文变量 {' + esc(v.en) + '}' : ''}">{${esc(v.cn)}}</button>`).join('')
              : '<span class="muted small">该模板当前未使用变量，可在下方通用变量中选择插入。</span>'}</div>
            <span class="tpl-vars-title" style="margin-top:8px">通用变量（所有模板均可插入）</span>
            <div class="tpl-var-chips" id="tplCommonVarChips">${commonVars.map(v => `<button type="button" class="var-chip" data-var="${esc(v.cn)}" title="${esc((TPL_STATE.hints && TPL_STATE.hints[v.en]) || ('插入 {' + v.cn + '}'))}${v.en && v.en !== v.cn ? ' · 英文变量 {' + v.en + '}' : ''}">{${esc(v.cn)}}</button>`).join('')}</div>
            <div class="muted small" style="margin-top:6px">变量区别：<code>{成员}</code> = 成员称呼（昵称优先，缺失回退 openid 尾号，不触发 @）；<code>{成员昵称}</code> = 纯成员昵称（同样回退尾号）；<code>{@成员}</code> = 真正的 @ 提醒；<code>{机器人昵称}</code> = 当前 QQ 机器人昵称（自动获取）。</div>
          </div>
          <div class="tpl-actions">
            <button type="button" class="btn" id="tplSave">保存模板</button>
            <button type="button" class="btn ghost" id="tplPreview">刷新预览</button>
            <button type="button" class="btn ghost" id="tplReset"${row.scope === 'builtin' ? ' disabled title="当前已是内置默认模板"' : ''}>恢复默认</button>
          </div>
        </section>
        <section class="tpl-col tpl-pv" aria-label="发送效果预览">
          <div class="tpl-pv-head">
            <h4>群聊里的样子</h4>
            <button type="button" class="btn ghost small" id="tplPvRaw">${TPL_STATE.showRaw ? '收起原文' : '查看原文'}</button>
          </div>
          <div class="tpl-chat">
            <div class="tpl-msg">
              <div class="tpl-av" aria-hidden="true">Q</div>
              <div class="tpl-bubble${row.type === 'markdown' ? ' md' : ''}" id="tplBubble">${row.type === 'image' ? tplImagePreviewHtml(img, tplSampleVars((($('#tplContent') || {}).value) || row.content || initialText, row)) + (initialText ? `<div class="tpl-caption">${esc(initialText)}</div>` : '<div class="tpl-media-empty">图片说明为空</div>') : (initialText ? (row.type === 'markdown' ? renderMarkdown(initialText) : esc(initialText)) : '（内容为空）')}</div>
            </div>
          </div>
          <pre class="mono tpl-raw${TPL_STATE.showRaw ? '' : ' hidden'}" id="tplRawOut">${esc(initialText)}</pre>
          <p class="muted small">预览使用示例数据（小明 / 示例群 / 3 …），不会发给真实群。<span id="tplPvNote">${esc(TPL_STATE.previewNote || '')}</span></p>
        </section>
      </div>
      <details class="tpl-adv" id="tplAdv"${TPL_STATE.adv ? ' open' : ''}>
        <summary>高级信息（模板标识 / 作用域 / 变量对照）</summary>
        <div class="tpl-adv-body">
          <div><span class="muted">模板标识</span> <code class="tpl-code">${esc(row.key)}</code></div>
          <div><span class="muted">当前状态</span> ${esc(TPL_SCOPE_SHORT[row.scope] || '内置')}${row.scope === 'builtin' ? '（未自定义，保存后会成为自定义模板）' : ''}</div>
          <div><span class="muted">分类</span> ${esc(tplCatLabel(row._cat))}${row.categoryRaw ? ` <span class="muted small">（后端分类：${esc(row.categoryRaw)}）</span>` : ' <span class="muted small">（后端未提供分类，按模板标识归类）</span>'}</div>
          <div><span class="muted">变量对照</span> ${vars.length
            ? vars.map(v => `<code class="tpl-code">${esc(v.en && v.en !== v.cn ? '{' + v.en + '} → {' + v.cn + '}' : '{' + v.cn + '}')}</code>`).join(' ')
            : '<span class="muted small">无</span>'}</div>
          <div><span class="muted">后端变量表</span> <span class="muted small">共 ${vmapTotal} 个，这里只展示当前模板用到的 ${vars.length} 个</span></div>
          ${row.hint ? `<div><span class="muted">后端提示</span> ${esc(row.hint)}</div>` : ''}
          ${row.image ? `<div><span class="muted">图片配置（当前值）</span><pre class="mono">${esc(JSON.stringify(row.image, null, 2))}</pre></div>` : ''}
        </div>
      </details>
    </div>`;
  TPL_STATE.snap = {
    key: row.key, content: row.content, type: row.type, scope: scopeVal,
    image: {
      source: imgSource, url: String(img.url || ''), path: String(img.path || ''),
      html: String(img.html || ''), width: Number(img.width || 0), height: Number(img.height || 0),
    },
  };
  TPL_STATE.dirty = false;
  tplBindMain();
  tplSyncImageFields();
  // 只刷新页标题旁作用域徽标（附“本模板：本群覆盖/全局自定义/内置”），不重建 page-title / tpl-shell
  applyScopeChrome();
}
/* 右栏事件绑定（每次重绘后重新绑定到新节点） */
export function tplBindMain() {
  const ta = $('#tplContent');
  if (ta) ta.addEventListener('input', tplOnEdit);
  const ty = $('#tplType');
  if (ty) ty.addEventListener('change', () => {
    const cfg = $('#tplImageCfg');
    if (cfg) cfg.classList.toggle('hidden', (ty.value || '') !== 'image');
    tplSyncImageFields();
    tplUpdateDirty();
    scheduleTplPreview(400);
  });
  const imgSrc = $('#tplImageSource');
  if (imgSrc) imgSrc.addEventListener('change', () => { tplSyncImageFields(); tplUpdateDirty(); scheduleTplPreview(300); });
  ['tplImageUrl', 'tplImagePath', 'tplImageHtml', 'tplImageWidth', 'tplImageHeight'].forEach(id => {
    const el = $('#' + id);
    if (el) el.addEventListener('input', () => { tplUpdateDirty(); scheduleTplPreview(400); });
  });
  const sc = $('#tplScope');
  if (sc) sc.addEventListener('change', tplOnScopeChange);
  ['#tplVarChips', '#tplCommonVarChips'].forEach(sel => {
    const chips = $(sel);
    if (chips) chips.addEventListener('click', (e) => {
      const b = e.target && e.target.closest ? e.target.closest('[data-var]') : null;
      if (b) tplInsertVar(b.getAttribute('data-var'));
    });
  });
  const save = $('#tplSave'); if (save) save.addEventListener('click', tplSave);
  const pv = $('#tplPreview'); if (pv) pv.addEventListener('click', () => scheduleTplPreview(0));
  const rs = $('#tplReset'); if (rs) rs.addEventListener('click', tplReset);
  const back = $('#tplBack'); if (back) back.addEventListener('click', () => { TPL_STATE.mobileDetail = false; tplSyncShell(); });
  const rawBtn = $('#tplPvRaw'); if (rawBtn) rawBtn.addEventListener('click', tplToggleRaw);
  const adv = $('#tplAdv'); if (adv) adv.addEventListener('toggle', () => { TPL_STATE.adv = !!adv.open; });
}
export function tplSyncImageFields() {
  const sel = $('#tplImageSource');
  const src = sel ? sel.value : 'url';
  const set = (id, show) => { const el = $('#' + id); if (el) el.classList.toggle('hidden', !show); };
  set('tplImageUrlField', src === 'url');
  set('tplImagePathField', src === 'local');
  set('tplImageHtmlField', src === 'html');
}
/* 读取图片配置表单（仅在 type=image 时随保存提交） */
export function tplReadImage(row) {
  const base = (row && row.image && typeof row.image === 'object') ? row.image : {};
  const val = (id, fallback) => { const el = $('#' + id); return el ? el.value : fallback; };
  const baseSrc = ['url', 'local', 'html'].indexOf(String(base.source || 'url')) >= 0 ? String(base.source || 'url') : 'url';
  const rawSrc = val('tplImageSource', baseSrc);
  const source = ['url', 'local', 'html'].indexOf(rawSrc) >= 0 ? rawSrc : baseSrc;
  const num = (v) => { const n = Number(v); return Number.isFinite(n) ? Math.max(0, Math.min(4096, Math.trunc(n))) : 0; };
  return {
    source,
    url: String(val('tplImageUrl', base.url || '') || ''),
    path: String(val('tplImagePath', base.path || '') || ''),
    html: String(val('tplImageHtml', base.html || '') || ''),
    width: num(val('tplImageWidth', base.width || 0)),
    height: num(val('tplImageHeight', base.height || 0)),
  };
}
/* 与打开时的快照比对，决定是否显示「未保存修改」徽标与保存按钮高亮 */
export function tplUpdateDirty() {
  const snap = TPL_STATE.snap;
  const ta = $('#tplContent');
  if (!snap || !ta) return;
  const ty = $('#tplType');
  const sc = $('#tplScope');
  const img = snap.image ? tplReadImage(tplRow()) : null;
  const si = snap.image || {};
  const imgDirty = !!img && (img.source !== si.source || img.url !== si.url || img.path !== si.path ||
    img.html !== si.html || img.width !== si.width || img.height !== si.height);
  const dirty = ta.value !== snap.content || (ty && ty.value !== snap.type) || (sc && sc.value !== snap.scope) || imgDirty;
  TPL_STATE.dirty = dirty;
  const badge = $('#tplDirtyBadge');
  if (badge) badge.classList.toggle('hidden', !dirty);
  const btn = $('#tplSave');
  if (btn) btn.classList.toggle('is-dirty', dirty);
}
export function tplUpdateScopeNote() {
  const sel = $('#tplScope');
  const note = $('#tplScopeNote');
  if (!sel || !note) return;
  const scope = sel.value === 'global' ? 'global' : 'group';
  note.textContent = tplScopeNote(scope);
  note.classList.toggle('global', scope === 'global');
  // 作用域二分条同步变色：group=本群覆盖 / global=所有群生效
  const bar = $('#tplScopeBar');
  if (bar) bar.dataset.mode = scope;
}
/* 保存覆盖方式切换：从本群覆盖改为“所有群生效”需二次确认，取消则回滚下拉值 */
export async function tplOnScopeChange(e) {
  const sel = e.target;
  const next = sel.value === 'global' ? 'global' : 'group';
  const snapScope = (TPL_STATE.snap && TPL_STATE.snap.scope) === 'global' ? 'global' : 'group';
  if (next === 'global' && snapScope !== 'global') {
    const ok = await uiConfirm('改为“所有群生效”后，保存会把这份通知模板应用到所有群，各群原有的单独设置会被忽略。\n\n确定要切换吗？');
    if (!ok) { sel.value = snapScope; tplUpdateScopeNote(); return; }
  }
  tplUpdateScopeNote();
  tplUpdateDirty();
}
export function tplOnEdit() {
  tplUpdateDirty();
  const ta = $('#tplContent');
  const cnt = $('#tplCount');
  if (ta && cnt) cnt.textContent = ta.value.length + ' 字';
  scheduleTplPreview(400);
}
/* 记录最后一次聚焦的可编辑模板字段（点击变量按钮时 button 会抢走焦点） */
const TPL_EDIT_FIELDS = ['#tplImageHtml', '#tplImageUrl', '#tplImagePath', '#tplContent'];
let TPL_LAST_FIELD = '#tplContent';
if (typeof document !== 'undefined') {
  document.addEventListener('focusin', (e) => {
    const t = e.target;
    if (t && t.id && TPL_EDIT_FIELDS.includes('#' + t.id)) TPL_LAST_FIELD = '#' + t.id;
  });
}
/* 在光标处插入 {变量} 占位符 */
export function tplInsertVar(name) {
  // 插入到最后聚焦的正文 / HTML / URL / 本地路径输入框；默认正文内容
  const active = document.activeElement;
  let ta = null;
  if (active && active.id && TPL_EDIT_FIELDS.includes('#' + active.id)) ta = active;
  if (!ta) ta = $(TPL_LAST_FIELD) || $('#tplContent');
  const token = '{' + String(name == null ? '' : name).trim() + '}';
  if (!ta || token === '{}') return;
  const start = typeof ta.selectionStart === 'number' ? ta.selectionStart : ta.value.length;
  const end = typeof ta.selectionEnd === 'number' ? ta.selectionEnd : start;
  ta.value = ta.value.slice(0, start) + token + ta.value.slice(end);
  const pos = start + token.length;
  ta.focus();
  try { ta.setSelectionRange(pos, pos); } catch (_) { /* 个别环境不支持 setSelectionRange 时忽略 */ }
  tplOnEdit();
}
export function tplToggleRaw() {
  TPL_STATE.showRaw = !TPL_STATE.showRaw;
  const raw = $('#tplRawOut');
  if (raw) raw.classList.toggle('hidden', !TPL_STATE.showRaw);
  const btn = $('#tplPvRaw');
  if (btn) btn.textContent = TPL_STATE.showRaw ? '收起原文' : '查看原文';
}
/* 预览防抖：delay>0 时延迟渲染，delay=0 立即渲染 */
export function scheduleTplPreview(delay) {
  clearTimeout(TPL_STATE.pvTimer);
  if (delay > 0) { TPL_STATE.pvTimer = setTimeout(tplRunPreview, delay); return; }
  tplRunPreview();
}
// 预览：POST templates/preview（示例数据），失败时降级为本地示例值渲染；用 seq 丢弃过期响应
export async function tplRunPreview() {
  const row = tplRow();
  const ta = $('#tplContent');
  if (!row || !ta) return;
  const content = ta.value;
  const typeSel = $('#tplType');
  const typeNow = typeSel ? typeSel.value : row.type;
  const vars = tplSampleVars(content, row);
  const seq = ++TPL_STATE.pvSeq;
  let text = '';
  let note = '';
  try {
    const x = await apiPost('templates/preview', { group_id: S.groupId || '', key: row.key, content, variables: vars });
    if (seq !== TPL_STATE.pvSeq) return;
    if (x && typeof x.preview === 'string') text = x.preview;
    else if (x && typeof x.content === 'string') text = x.content;
    else text = tplLocalRender(content, vars);
  } catch (e) {
    if (seq !== TPL_STATE.pvSeq) return;
    text = tplLocalRender(content, vars);
    note = '（预览接口暂时不可用，已用本地示例值渲染）';
  }
  const taNow = $('#tplContent');
  if (taNow && taNow.value !== content) return;
  tplRenderPreview(text, note, { key: row.key, type: typeNow, image: tplReadImage(row) });
}
/* 把预览文本写进气泡/原文区（markdown 类型走 md.js 渲染，其它按纯文本转义） */
export function tplRenderPreview(text, note, row) {
  TPL_STATE.previewText = String(text == null ? '' : text);
  TPL_STATE.previewNote = note || '';
  if (row && row.key) TPL_STATE.previewKey = row.key;
  const body = TPL_STATE.previewText;
  const bubble = $('#tplBubble');
  if (bubble) {
    const isMd = !!(row && row.type === 'markdown');
    const isImage = !!(row && row.type === 'image');
    if (isImage) {
      bubble.innerHTML = tplImagePreviewHtml(row.image, tplSampleVars((($('#tplContent') || {}).value) || body, row)) + (body.trim() ? `<div class="tpl-caption">${esc(body)}</div>` : '<div class="tpl-media-empty">图片说明为空</div>');
      bubble.classList.remove('empty-text'); bubble.classList.remove('md');
    } else if (body.trim()) {
      bubble.innerHTML = isMd ? renderMarkdown(body) : esc(body);
      bubble.classList.remove('empty-text'); bubble.classList.toggle('md', isMd);
    } else {
      bubble.textContent = '（内容为空）';
      bubble.classList.add('empty-text'); bubble.classList.toggle('md', isMd);
    }
  }
  const raw = $('#tplRawOut');
  if (raw) raw.textContent = body;
  const noteEl = $('#tplPvNote');
  if (noteEl) noteEl.textContent = note || '';
}
// 拉取模板列表：GET templates?group_id= → {templates, variable_map}；保留当前选中项（失效时回退首项）
export async function tplFetch() {
  TPL_STATE.loading = true;
  TPL_STATE.error = '';
  renderTplList();
  try {
    const r = await apiGet('templates', { group_id: S.groupId || '' });
    const list = (r && Array.isArray(r.templates)) ? r.templates : [];
    const _catOrder = TPL_CATS.map(c => c.id);
    TPL_STATE.list = list.map(tplNormalize).sort((a, b) => {
      const ca = _catOrder.indexOf(a._cat), cb = _catOrder.indexOf(b._cat);
      if (ca !== cb) return (ca < 0 ? 99 : ca) - (cb < 0 ? 99 : cb);
      return tplDisplayName(a).localeCompare(tplDisplayName(b), 'zh-CN') || a.key.localeCompare(b.key);
    });
    TPL_STATE.vmap = (r && r.variable_map && typeof r.variable_map === 'object') ? r.variable_map : {};
    TPL_STATE.hints = (r && r.variable_hints && typeof r.variable_hints === 'object') ? r.variable_hints : {};
    TPL_STATE.loading = false;
    if (!TPL_STATE.key || !TPL_STATE.list.some(t => t.key === TPL_STATE.key)) TPL_STATE.key = tplDefaultKey();
  } catch (e) {
    TPL_STATE.loading = false;
    TPL_STATE.error = (e && e.message) ? e.message : '加载失败';
    TPL_STATE.list = [];
  }
  TPL_STATE.dirty = false;
  renderTplChips();
  renderTplList();
  renderTplMain();
  if (!TPL_STATE.error && tplRow()) scheduleTplPreview(0);
}
/* 保存模板：POST templates {scope, group_id, key, type, content, image}
 * scope='global' 会覆盖所有群，必须先二次确认；scope='group' 必须有当前群。返回是否保存成功。 */
export async function tplSave() {
  const row = tplRow();
  const ta = $('#tplContent');
  if (!row || !ta) return false;
  const scopeSel = $('#tplScope');
  const scope = (scopeSel && scopeSel.value === 'global') ? 'global' : 'group';
  const typeSel = $('#tplType');
  const type = (typeSel && typeSel.value) || row.type;
  const gid = S.groupId || '';
  if (scope === 'group' && !gid) { toast('请先在上方选择当前群，或改用“所有群生效”', true); return false; }
  if (scope === 'global') {
    if (!await uiConfirm('保存为“所有群生效”会覆盖所有群的这份通知模板，各群原有的单独设置会被忽略。\n\n确定保存吗？')) return false;
  }
  const image = tplReadImage(row);
  const btn = $('#tplSave');
  if (btn) btn.disabled = true;
  try {
    await apiPost('templates', { scope, group_id: scope === 'group' ? gid : '', key: row.key, type, content: ta.value, image });
    toast(scope === 'global' ? '已保存：所有群生效' : '已保存：仅本群生效');
    await tplFetch();
    return true;
  } catch (e) {
    toast('保存失败：' + (e && e.message ? e.message : e), true);
    if (btn) btn.disabled = false;
    return false;
  }
}
/* 恢复默认：按当前模板的生效层级（global/group）DELETE 对应自定义，回到上一层默认 */
export async function tplReset() {
  const row = tplRow();
  if (!row) return;
  if (row.scope === 'builtin') { toast('当前已是内置默认模板', true); return; }
  const scope = row.scope === 'global' ? 'global' : 'group';
  const gid = S.groupId || '';
  if (scope === 'group' && !gid) { toast('请先在上方选择当前群', true); return; }
  const where = scope === 'global' ? '所有群的全局自定义内容' : ('「' + tplGroupName() + '」的本群自定义内容');
  if (!await uiConfirm('恢复默认会删除' + where + '，退回到上一层默认（全局或内置默认）。继续吗？')) return;
  try {
    await apiPost('templates/reset', { scope, group_id: scope === 'group' ? gid : '', key: row.key });
    toast('已恢复默认模板');
    await tplFetch();
  } catch (e) {
    toast('恢复失败：' + (e && e.message ? e.message : e), true);
  }
}
