/* logs.js —— 日志页逻辑片段（HTML 生成 + 数据加载 + 审计实时流 SSE），由 pages/logs.js 组装成页面。
 * 依赖方向：state.js（LOG_STATE/LOG_CATS_SEED）→ ui.js → api.js → 本文件；不依赖 app.js，可被切页后继续持流。
 * 职责分离：
 * - 审计日志主区域：服务端筛选（GET audit_log）+ 按天分组 + 增量/提示条；
 * - 审计实时流：唯一 SSE 通道 subscribeSSE('audit_log/stream', ..., {history:1})，状态存 LOG_STATE.live，
 *   切页不关闭、回调按 DOM 是否存在决定增量插入 / 入缓冲，回到日志页补放（不丢不重）；
 * - 运行诊断：GET logs?limit=N 静态查询 + 前端过滤（不做 SSE）；每日日志文件按需 GET logs/files、logs/file。
 */
import { apiGet, subscribeSSE } from './api.js';
import { $, esc, toast, pill, rawBlock, resultTone } from './ui.js';
import { LOG_STATE, LOG_CATS_SEED } from './state.js';

/* ---------- 级别 / 时间 / 折叠等基础辅助 ---------- */
// 长消息折叠：不按固定字数判定——统一先按 line-clamp 渲染，再由 logApplyClamp 按真实溢出
// （scrollHeight > clientHeight）决定是否保留折叠并显示「展开全部」，宽屏下恰好放得下的长消息不再出现空按钮。

/* ---------- 中文结构化字段（后端已下发 *label 字段；此处只做旧数据/旧事件的兜底映射） ---------- */
export const LOG_LEVEL_LABELS = { DEBUG: '调试', INFO: '信息', WARN: '警告', WARNING: '警告', ERROR: '错误', CRITICAL: '严重', CRIT: '严重' };
const LOG_LEVEL_ALIAS = { '调试': 'DEBUG', '信息': 'INFO', '警告': 'WARN', '严重': 'CRITICAL', '错误': 'ERROR', 'CRIT': 'CRITICAL' };
const LOG_MODULE_LABELS = {
  moderation: '内容审核', qq_events: 'QQ事件', approval: '入群审批', approvals: '入群审批', auto_approval: '自动审批',
  autoapproval: '自动审批', command: '命令执行', templates: '通知模板', template: '通知模板', rules: '群规管理',
  'rules/rejoin': '退群复入', lexicon: '词库管理', lexicons: '词库管理', members: '成员管理', member: '成员管理',
  backup: '备份管理', system: '系统运行', settings: '系统设置', 'web/settings': '系统设置', 'web/group_settings': '群设置',
  'web/templates': '通知模板', 'web/approval': '入群审批', 'web/members': '成员管理', 'web/member': '成员管理',
  'web/rules': '群规管理', 'web/lexicons': '词库管理', 'web/groups': '群管理', web_api: '网页接口', logs: '日志管理',
  audit: '审计日志', evidence: '证据库', appeals: '申诉处理', appeal: '申诉处理', verdicts: '审核记录',
  penalties: '处罚记录', todo: '待办处理', maintenance: '系统维护', stats: '数据统计', reports: '举报处理',
  report: '举报处理', notification: '通知发送', reply: '消息回复', permission: '权限校验', cleanup: '定时清理',
  api: '网页接口', config: '配置加载', model: '模型审核', vision: '图片审核', stt: '语音转写', media: '媒体处理',
  group: '群管理', groups: '群管理', message: '群消息', logger: '日志系统', action: '审核处罚',
};
const LOG_ACTION_LABELS = {
  receive: '收到消息', send: '发送消息', reply: '回复消息', poll: '查询入群申请', join_request: '收到入群申请',
  approve: '通过入群申请', reject: '拒绝入群申请', decline: '拒绝入群申请', model: '模型审核', vision: '图片审核',
  stt: '语音转写', report: '处理举报', cleanup: '清理数据', backup: '备份', restore: '恢复备份', export: '导出',
  import: '导入', create: '创建', update: '修改', delete: '删除', clear: '清空', reset: '重置', toggle: '切换状态',
  enable: '启用', disable: '停用', set: '设置', add: '新增', remove: '移除', list: '查看列表', get: '查询',
  save: '保存', test: '测试', run: '执行', execute: '执行', notify: '发送通知', notify_admins: '提醒管理员',
  admin_check: '权限检查', audit: '审计记录', install: '安装事件钩子', seed: '初始化', sync: '同步',
  refresh: '刷新', mark_left: '标记退群', purge: '清理群数据', rename: '重命名', revoke: '撤销处罚', resolve: '处理',
  dismiss: '忽略', prune: '清理过期数据', repair: '自检修复', selfcheck: '自检', apply_template: '套用模板',
  transfer: '复制群规', whitelist: '白名单操作', save_rule: '保存群规', start: '开始', finish: '完成',
  error: '异常处理', fetch: '获取', upsert: '保存词库', recall: '撤回消息', mute: '禁言成员', unmute: '解除禁言',
  kick: '移出成员', text_review: '文本审核', review: '审核', violation: '判定违规', verdict: '生成审核判定',
  handle: '处理消息', delete_file: '删除日志文件', delete_all: '全部清理', clear_all: '全部清空',
};
const LOG_RESULT_LABELS = {
  ok: '成功', success: '成功', done: '完成', start: '开始', failed: '失败', fail: '失败', error: '失败',
  skip: '已跳过', skipped: '已跳过', denied: '已拒绝', timeout: '超时', fetched: '已获取', cached: '已命中缓存',
  not_found: '未找到', warn: '警告', allowed: '通过', new: '有新记录', test_mode: '测试模式', fallback: '已降级',
  rate_limited: '触发限流', received: '已接收', retry: '重试中', canceled: '已取消',
};
const LOG_KV_LABELS = {
  keys: '修改字段', key: '模板标识', group: '群', gid: '群', tail: '成员尾号', count: '数量', total: '总数',
  sid: '策略ID', id: '记录ID', name: '名称', size: '大小', type: '类型', scope: '作用域', result: '结果',
  error: '错误', ms: '耗时毫秒', source: '来源', filename: '文件名', targets: '目标数量', removed: '移除数量',
  added: '新增数量', imported: '导入数量', updated: '更新数量', copied: '复制数量', enabled: '启用', ok: '成功',
  operator: '操作人', user: '成员', uid: '成员', content: '内容', version: '版本', instances: '实例数',
  attempt: '尝试次数', action: '动作', method: '方法', code: '错误码', message: '信息', reason: '原因',
  days: '天数', keep_days: '保留天数', op: '动作', sender: '发送者', lines: '行数', files: '文件数',
};
const LOG_ACTION_WORDS = [
  ['update', '修改'], ['set', '设置'], ['create', '创建'], ['created', '创建'], ['delete', '删除'],
  ['deleted', '删除'], ['clear', '清空'], ['export', '导出'], ['import', '导入'], ['toggle', '切换状态'],
  ['approve', '通过入群申请'], ['reject', '拒绝入群申请'], ['add', '新增'], ['remove', '移除'],
  ['resolve', '处理'], ['dismiss', '忽略'], ['prune', '清理过期记录'], ['restore', '恢复备份'], ['save', '保存'],
  ['repair', '修复'], ['sync', '同步'], ['refresh', '刷新'], ['reset', '重置'], ['rename', '重命名'],
  ['revoke', '撤销'], ['purge', '清理群数据'], ['seed', '初始化'], ['install', '安装'], ['cleanup', '清理'],
  ['delete all files', '删除全部日志文件'], ['delete file', '删除日志文件'], ['clear count=', '清空审计日志'],
  ['clear all', '全部清空'],
];

// 去掉值为空 / '-' 的字段（后端用 '-' 表示无该维度信息，不展示避免噪声）
function logFieldText(v) {
  const s = String(v == null ? '' : v).trim();
  return (!s || s === '-' || s === 'null' || s === 'undefined') ? '' : s;
}
export function logLevelLabel(level, hint) {
  const h = logFieldText(hint);
  if (h) return h;
  const up = String(level || 'INFO').trim().toUpperCase();
  return LOG_LEVEL_LABELS[up] || LOG_LEVEL_LABELS[LOG_LEVEL_ALIAS[String(level || '').trim()]] || String(level || '信息');
}
// 功能模块中文名：优先用后端 module_label；缺则剥掉 audit//web/ 前缀后查表，查不到保留原值
export function logModuleLabel(module, hint) {
  const h = logFieldText(hint);
  if (h) return h;
  const raw = String(module == null ? '' : module).trim();
  if (!raw) return '未知功能';
  const low = raw.toLowerCase();
  let clean = low;
  for (const p of ['audit/', 'web/']) if (clean.startsWith(p)) clean = clean.slice(p.length);
  if (LOG_MODULE_LABELS[low]) return LOG_MODULE_LABELS[low];
  if (LOG_MODULE_LABELS[clean]) return LOG_MODULE_LABELS[clean];
  for (const k of Object.keys(LOG_MODULE_LABELS).sort((a, b) => b.length - a.length)) {
    if (clean.indexOf(k) >= 0) return LOG_MODULE_LABELS[k];
  }
  return raw;
}
export function logActionLabel(rawAction, hint) {
  const h = logFieldText(hint);
  if (h) return h;
  const raw = logFieldText(rawAction);
  if (!raw) return '';
  if (/[\u4e00-\u9fff]/.test(raw)) return raw;
  const low = raw.toLowerCase();
  if (LOG_ACTION_LABELS[low]) return LOG_ACTION_LABELS[low];
  const tail = low.replace(/\/+$/, '').split('/').pop();
  return LOG_ACTION_LABELS[tail] || raw;
}
export function logResultLabel(rawResult, hint) {
  const h = logFieldText(hint);
  if (h) return h;
  const raw = logFieldText(rawResult);
  if (!raw) return '';
  return LOG_RESULT_LABELS[raw.toLowerCase()] || raw;
}
// 旧英文 key=value 片段中文化（只翻译已知 key，未知原样保留）
function logTranslateTokens(text) {
  let out = String(text == null ? '' : text);
  out = out.replace(/\b([A-Za-z_][A-Za-z0-9_]*)=([^\s,，;；]+)/g, (m, k, v) => {
    const key = String(k).toLowerCase();
    const label = LOG_KV_LABELS[key];
    if (!label) return m;
    let val = v;
    if (key === 'enabled' || key === 'ok') {
      const low = String(v).toLowerCase();
      val = (low === 'true' || low === '1' || low === 'yes') ? '是' : ((low === 'false' || low === '0' || low === 'no') ? '否' : v);
    }
    return `${label}：${val}`;
  });
  return out.replace(/ \| /g, '；').replace(/; /g, '；');
}
// 旧英文审计 message → {action, content} 兜底翻译（后端新数据已直接给中文 action/content）
export function logTranslateMessage(module, message) {
  const raw = String(message == null ? '' : message).trim();
  if (!raw) return { action: '', content: '' };
  const low = raw.toLowerCase();
  let action = ''; let rest = raw;
  for (const [prefix, cn] of LOG_ACTION_WORDS) {
    if (low.startsWith(prefix)) { action = cn; rest = raw.slice(prefix.length).trim(); break; }
  }
  if (!action) {
    const ml = logModuleLabel(module);
    action = ml && ml !== module ? `${ml}操作` : '记录事件';
  }
  let body = logTranslateTokens(rest || raw).replace(/\b(ok|done|success)$/i, '').trim().replace(/^[：:;；\s]+|[：:;；\s]+$/g, '');
  if (!body) body = '无补充说明';
  if (body.indexOf(action) < 0) body = `${action}：${body}`;
  return { action: action.slice(0, 60), content: body.slice(0, 500) };
}
// 内容已以「动作：」开头时去掉重复前缀，避免动作标签与内容重复
function stripActionPrefix(action, content) {
  const c = String(content == null ? '' : content).trim(); const a = String(action || '').trim();
  if (!a || !c) return c;
  for (const sep of ['：', ':']) {
    if (c.startsWith(a + sep)) { const r = c.slice(a.length + 1).trim(); if (r) return r; }
  }
  return c;
}

// 级别 → 显示文案 + 语义色 class（ERROR 红 / WARN 橙 / INFO 冰青）；未知级别保留原文并按 INFO 处理。
export function logLevel(level) {
  const rawIn = String(level == null ? '' : level).trim();
  const up = rawIn.toUpperCase();
  const raw = LOG_LEVEL_ALIAS[rawIn] || LOG_LEVEL_ALIAS[up] || up || 'INFO';
  const cls = (raw === 'ERROR' || raw === 'CRITICAL' || raw === 'CRIT') ? 'err'
    : (raw === 'WARN' || raw === 'WARNING') ? 'warn' : 'info';
  return { raw, label: LOG_LEVEL_LABELS[raw] || rawIn || '信息', cls };
}
// 时间戳拆分：审计 ts 后端按 UTC 存成 2025-12-28T10:11:12Z，而「按天删除」后端用 substr(ts,1,10) 精确匹配，
// 所以这里直接用原始字符串取日期/时刻，避免本地时区换算后分组日期与删除参数对不上；解析失败再退回 Date。
export function logTsParts(ts) {
  const s = String(ts || '');
  const m = s.match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})/);
  if (m) return { date: m[1], time: m[2] };
  const d = new Date(s);
  if (!s || isNaN(d)) return { date: '未知日期', time: s || '--:--:--' };
  const p = (n) => String(n).padStart(2, '0');
  return { date: `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`,
    time: `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}` };
}
const LOG_WEEK = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
export function logWeekday(date) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return '';
  const d = new Date(date + 'T00:00:00Z');
  return isNaN(d) ? '' : LOG_WEEK[d.getUTCDay()];
}
// 消息内容块：.audit-msg / .runlog-msg 负责强制换行；先按折叠态渲染为候选，
// 渲染后由 logApplyClamp 按真实溢出量决定保留折叠态并追加「展开全部」按钮（点击委托处理）。
export function logMsgBlock(text, cls) {
  const s = String(text == null ? '' : text);
  return `<div class="log-msg-wrap"><div class="${cls} is-clamped">${esc(s || '(空)')}</div></div>`;
}
// 真实溢出判定：line-clamp 生效时未超出的消息 scrollHeight === clientHeight，此时解除折叠且不显示按钮；
// 容器尚未布局（宽度为 0，例如此刻不可见）无法量测时退回旧行为（保留折叠 + 按钮），避免内容被卡在折叠态。
export function logApplyClamp(root) {
  if (!root) return;
  const msgs = Array.from(root.querySelectorAll('.audit-msg.is-clamped'));
  if (!msgs.length) return;
  const measurable = !!root.clientWidth;
  const overflow = msgs.map(el => !measurable || el.scrollHeight > el.clientHeight + 1);
  msgs.forEach((el, i) => {
    if (!overflow[i]) { el.classList.remove('is-clamped'); return; }
    const wrap = el.closest('.log-msg-wrap');
    if (!wrap || wrap.querySelector('[data-toggle-msg]')) return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'log-more';
    btn.setAttribute('data-toggle-msg', '');
    btn.setAttribute('aria-expanded', 'false');
    btn.textContent = '展开全部';
    wrap.appendChild(btn);
  });
}
/* 折叠/展开单条日志消息（由审计列表的事件委托调用） */
export function logToggleMsg(btn) {
  const wrap = btn.closest('.log-msg-wrap'); if (!wrap) return;
  const msg = wrap.querySelector('.audit-msg, .runlog-msg'); if (!msg) return;
  const clamped = msg.classList.toggle('is-clamped');
  btn.textContent = clamped ? '展开全部' : '收起';
  btn.setAttribute('aria-expanded', clamped ? 'false' : 'true');
}

/* ---------- 审计筛选控件 ---------- */
export function logLevelOptionsHtml(cur) {
  const val = String(cur || '').toUpperCase();
  const levels = [['', '全部级别'], ['INFO', '信息'], ['WARN', '警告'], ['ERROR', '错误'], ['DEBUG', '调试']];
  return levels.map(([v, t]) => `<option value="${v}" ${v === val ? 'selected' : ''}>${t}</option>`).join('');
}
/* 分类码 → 中文功能名：优先使用后端 module_label（随审计行一并回填），缺则按模块表兜底 */
const LOG_CAT_LABELS = new Map();
export function registerLogCategoryLabel(raw, label) {
  const c = String(raw || '').trim(); const lb = String(label || '').trim();
  if (!c || !lb || lb === c) return false;
  if (LOG_CAT_LABELS.get(c) === lb) return false;
  LOG_CAT_LABELS.set(c, lb); return true;
}
export function logCategoryLabel(cat) {
  const raw = String(cat || '').trim();
  if (!raw) return '';
  return LOG_CAT_LABELS.get(raw) || logModuleLabel(raw);
}
// 下拉显示中文功能名，option 的 value 仍是后端真实 category 值（服务端筛选参数不变）
export function logCategoryOptionsHtml(cur) {
  const val = String(cur || '');
  const rawList = [...new Set([...LOG_STATE.cats, ...LOG_CATS_SEED])];
  const byLabel = new Map();
  rawList.forEach(c => { const lb = logCategoryLabel(c) || c; if (!byLabel.has(lb)) byLabel.set(lb, []); byLabel.get(lb).push(c); });
  // 同一中文名下若含真实值，优先用真实值作为 value；否则用首个值
  const entries = [...byLabel.entries()].map(([lb, raws]) => {
    const pick = raws.includes(val) ? val : (raws.find(x => logModuleLabel(x) === lb) || raws[0]);
    return { lb, value: pick, shown: lb };
  }).sort((a, b) => a.lb.localeCompare(b.lb, 'zh-Hans-CN'));
  const opts = [`<option value="" ${val === '' ? 'selected' : ''}>全部分类</option>`]
    .concat(entries.map(e => `<option value="${esc(e.value)}" ${e.value === val ? 'selected' : ''}>${esc(e.shown)}</option>`));
  if (val && !entries.some(e => e.value === val)) {
    const lb = logCategoryLabel(val);
    opts.push(`<option value="${esc(val)}" selected>${esc(lb === val ? val : lb)}</option>`);
  }
  return opts.join('');
}
export function syncLogCategoryOptions() {
  const sel = $('#afCategory'); if (!sel) return;
  const cur = sel.value || LOG_STATE.category || '';
  sel.innerHTML = logCategoryOptionsHtml(cur);
  sel.value = cur;
}
/* 重置审计筛选（只清筛选条件，不动列表与实时流） */
export function resetLogFilters() {
  LOG_STATE.level = ''; LOG_STATE.category = ''; LOG_STATE.q = ''; LOG_STATE.date = '';
  if ($('#afLevel')) $('#afLevel').value = '';
  if ($('#afQ')) $('#afQ').value = '';
  if ($('#afDate')) $('#afDate').value = '';
  if ($('#afCategory')) $('#afCategory').value = '';
  syncLogCategoryOptions();
}

/* ---------- 审计实时流辅助（仅审计事件；运行日志不走 SSE） ---------- */
export function auditIsFiltered() {
  return !!(LOG_STATE.level || LOG_STATE.category || LOG_STATE.q || LOG_STATE.date);
}
// 去重键：history=1 会回放缓冲区历史审计事件，可能与已加载列表重叠，避免重复插入/虚增总数
export function auditRowKey(r) {
  return [String(r.ts || ''), String(r.level || '').toUpperCase(), String(r.category || ''),
    String(r.content || r.message || '')].join('\u0001');
}
/* SSE 审计事件（LogBuffer entry）→ 审计行：保留中文字段（module_label/level_label/actor/action/content/result…），
 * 同时保留原始 message 作为兼容/折叠原文；后端 module 以 audit/ 开头，剥掉前缀作为分类码。 */
export function auditRowFromEvent(ev) {
  if (ev == null) return null;
  const nowIso = () => new Date().toISOString().replace(/\.\d+Z$/, 'Z');
  if (typeof ev !== 'object') {
    return { ts: nowIso(), level: 'INFO', level_label: '信息', module: 'audit', category: 'audit',
      module_label: '审计日志', message: String(ev), content: '', live: true };
  }
  const rawMod = String(ev.module || ev.category || '').trim();
  const category = rawMod.indexOf('audit/') === 0 ? rawMod.slice(6) : rawMod;
  const ts = ev.ts || ev.time || nowIso();
  const msg = ev.message != null ? ev.message : (ev.msg != null ? ev.msg : (ev.text != null ? ev.text : ''));
  return {
    index: ev.index, ts, level: ev.level || 'INFO', category,
    module: rawMod, module_label: ev.module_label || '',
    level_label: ev.level_label || '',
    bot: ev.bot || '', group_id: ev.group_id || ev.group || '',
    actor: ev.actor || '', action: ev.action || ev.op || '', action_label: ev.action_label || '',
    content: ev.content || '', result: ev.result || '', result_label: ev.result_label || '',
    message: String(msg == null ? '' : msg), text: ev.text || '', live: true,
  };
}
export function auditDisplayRows() { return LOG_STATE.audit.rows.concat(LOG_STATE.audit.live); }
export function auditDisplayTotal() { return LOG_STATE.audit.total + LOG_STATE.audit.live.length; }
export function renderAuditCount() {
  if (!LOG_STATE.audit.loaded) return;
  const el = $('#auditCount'); if (!el) return;
  const rows = auditDisplayRows();
  const total = auditDisplayTotal();
  el.textContent = auditIsFiltered() ? `筛选命中 ${total} 条`
    : (total > rows.length ? `共 ${total} 条 · 已加载 ${rows.length}` : `共 ${total} 条`);
}
// “有 N 条新审计日志，点击刷新”提示条：筛选或查看旧日期时不把新条目混入当前结果
export function applyAuditBanner() {
  const el = $('#auditNewBanner'); if (!el) return;
  const n = LOG_STATE.audit.newCount;
  if (n > 0) { el.textContent = `有 ${n} 条新审计日志，点击刷新`; el.classList.remove('hidden'); }
  else { el.textContent = ''; el.classList.add('hidden'); }
}
// 用“服务端基线 + 前端实时增量”重绘审计分组，保证分组条数与按天删除按钮一致
export function renderAuditFromState() {
  const box = $('#auditBody'); if (!box) return;
  if (!LOG_STATE.audit.loaded) return;
  const rows = auditDisplayRows();
  renderAuditCount();
  box.innerHTML = rows.length ? logAuditGroupsHtml(rows, auditDisplayTotal()) : logAuditEmptyHtml();
  logApplyClamp(box);
  applyAuditBanner();
}
// 仅“未筛选 + 已加载 + 停留在最新视图（列表未滚动离开顶部）”才直接增量插入
export function auditCanInlineInsert() {
  if (!LOG_STATE.audit.loaded) return false;
  if (auditIsFiltered()) return false;
  const box = $('#auditBody'); if (!box) return false;
  if (box.scrollTop > 8) return false;
  return true;
}
export function insertAuditLiveRow(row) {
  LOG_STATE.audit.live.push(row);
  const box = $('#auditBody');
  const groups = box && box.querySelector('.audit-groups');
  if (!box || !groups) { renderAuditFromState(); return; }
  const date = logTsParts(row.ts).date;
  const group = Array.from(groups.querySelectorAll('details.audit-group')).find(g => g.dataset.date === date);
  const entries = group && group.querySelector('.audit-entries');
  if (!group || !entries) {
    // 新日期分组尚不存在（跨天）→ 用合并数据重渲染，保证日期组倒序与分组头一致
    renderAuditFromState(); return;
  }
  // 组内最新在前：DOM 级增量插入，不重建整表，保留用户已展开/折叠状态
  entries.insertAdjacentHTML('afterbegin', logAuditItemHtml(row));
  const count = entries.querySelectorAll('.audit-item').length;
  const badge = group.querySelector('.audit-group-head .badge');
  if (badge) badge.textContent = `${count} 条`;
  logApplyClamp(entries);
}
export function applyAuditLiveEvent(data) {
  const row = auditRowFromEvent(data);
  if (!row) return;
  // 非日志页（DOM 不存在）或基线尚未加载完成（切页/刷新中）：先入待处理缓冲，
  // 不触碰 DOM、不报错；回到日志页并加载完基线后由 flushAuditLivePending() 补放。
  if (!$('#auditBody') || !LOG_STATE.audit.loaded) { LOG_STATE.live.pending.push(data); return; }
  const key = auditRowKey(row);
  if (LOG_STATE.audit.seen.has(key)) return;
  LOG_STATE.audit.seen.add(key);
  const cat = String(row.category || '').trim();
  let catChanged = registerLogCategoryLabel(cat, row.module_label);
  if (cat && !LOG_STATE.cats.has(cat)) { LOG_STATE.cats.add(cat); catChanged = true; }
  if (catChanged) syncLogCategoryOptions();
  if (auditCanInlineInsert()) insertAuditLiveRow(row);
  else { LOG_STATE.audit.newCount += 1; applyAuditBanner(); }
  renderAuditCount();
}
// 把非日志页/基线加载期间收到的审计事件补放到当前日志页（按去重键去重，不丢不重）
export function flushAuditLivePending() {
  const st = LOG_STATE.live;
  if (!st.pending.length) return;
  if (!$('#auditBody') || !LOG_STATE.audit.loaded) return;
  const buf = st.pending; st.pending = [];
  buf.forEach(d => applyAuditLiveEvent(d));
  renderAuditLiveUi();
}
export function handleAuditLiveEvent(data) {
  const st = LOG_STATE.live;
  if (!st.active) return;
  // 暂停期间收到的审计事件先缓存在前端，继续后再按同样规则插入/提示
  if (st.paused) { st.pausedBuf.push(data); renderAuditLiveUi(); return; }
  applyAuditLiveEvent(data);
}
// 统一渲染审计实时流连接状态（已连接 / 已停止 / 错误）与按钮状态
export function renderAuditLiveUi() {
  const st = LOG_STATE.live;
  const toggle = $('#auditLiveToggle');
  if (toggle) toggle.textContent = st.active ? '停止实时流' : '开启实时流';
  const stateEl = $('#auditLiveState');
  if (stateEl) {
    let text = '已停止', cls = '';
    // 错误状态仅改文案为“错误”，不把开关置为已停止：稍后自动重连（保持开启意图）
    if (st.state === 'error') { text = '错误'; cls = 'err'; }
    // 断线后保持开启意图：显示重连中，开关按钮仍为“停止实时流”，只能手动停止
    else if (st.active && st.state === 'reconnecting') { text = '重连中…'; cls = 'paused'; }
    else if (st.active && st.state === 'connected') {
      if (st.paused) {
        text = `已连接 · 已暂停${st.pausedBuf.length ? `（缓存 ${st.pausedBuf.length} 条）` : ''}`;
        cls = 'on paused';
      } else { text = '已连接'; cls = 'on'; }
    }
    stateEl.textContent = text;
    stateEl.className = 'sse-state' + (cls ? ' ' + cls : '');
    stateEl.dataset.state = st.state;
  }
  const pause = $('#auditLivePause');
  if (pause) {
    pause.disabled = !st.active;
    pause.textContent = st.paused ? '继续' : '暂停';
    pause.setAttribute('aria-pressed', st.paused ? 'true' : 'false');
  }
  const clearBtn = $('#auditLiveClear');
  if (clearBtn) {
    clearBtn.disabled = !st.active && !LOG_STATE.audit.live.length && !LOG_STATE.audit.newCount && !st.pausedBuf.length;
  }
}
// 关闭当前唯一的审计 SSE 句柄（仅手动停止 / 整页卸载 pagehide·beforeunload 走这里；切页不关闭）
// 只有这里会把开关置为“已停止”，并清除重连定时器与代次，使旧句柄回调不再触发重连
export function stopAuditLive() {
  const st = LOG_STATE.live;
  st.gen = (st.gen || 0) + 1; // 使在途/旧连接的回调失效
  if (st.reconnectTimer) { clearTimeout(st.reconnectTimer); st.reconnectTimer = null; }
  const h = st.handle;
  st.handle = null; st.active = false; st.paused = false; st.state = 'stopped'; st.pausedBuf = []; st.pending = [];
  try { if (h && h.close) h.close(); } catch (_) { /* 已断开忽略 */ }
  renderAuditLiveUi();
}
// 非手动断线（后端断开/网络波动）时保持开启意图，2 秒后自动重连；不叠加多个定时器
// keepState=true 时保留当前状态文案（onError 显示“错误”），否则显示“重连中…”
export function scheduleAuditReconnect(keepState) {
  const st = LOG_STATE.live;
  if (!st.active) return; // 已手动停止：不再重连（切页不影响重连意图）
  if (st.reconnectTimer) return; // 已有待执行重连，避免叠加重连/句柄
  if (!keepState) { st.state = 'reconnecting'; renderAuditLiveUi(); }
  st.reconnectTimer = setTimeout(() => {
    st.reconnectTimer = null;
    if (!st.active) return; // 期间被手动停止则放弃
    connectAuditLive(true);
  }, 2000);
}
// 建立唯一的审计 SSE 连接；isReconnect 用于状态显示
export async function connectAuditLive(isReconnect) {
  const st = LOG_STATE.live;
  if (!st.active) return;
  const myGen = (st.gen || 0) + 1;
  st.gen = myGen; // 本次连接代次：旧句柄的 onClose/onError 一律忽略
  // 旧句柄先关闭，避免重连后叠加多个 SSE 句柄
  const old = st.handle;
  st.handle = null;
  try { if (old && old.close) old.close(); } catch (_) { /* 旧句柄已断开忽略 */ }
  if (isReconnect) { st.state = 'reconnecting'; renderAuditLiveUi(); }
  let handle = null;
  try {
    // 审计 SSE 协议：subscribeSSE('audit_log/stream', handlers, {history:1})；
    // 不再订阅 logs/stream —— 运行日志已改为运行诊断区静态查询。
    handle = await subscribeSSE('audit_log/stream', {
      onMessage: (data) => {
        if (st.gen !== myGen) return; // 已废弃连接的事件丢弃
        handleAuditLiveEvent(data);
      },
      onError: (err) => {
        if (st.gen !== myGen) return;
        // 显示错误但保持开启意图（不置为已停止），稍后自动重连
        st.state = 'error';
        renderAuditLiveUi();
        toast('审计实时流错误：' + (err && err.message ? err.message : err), true);
        scheduleAuditReconnect(true);
      },
      onClose: () => {
        if (st.gen !== myGen) return; // 旧句柄关闭，忽略
        st.handle = null;
        // 手动停止/整页卸载时 active 已为 false，不再重连；否则保持 paused/pausedBuf 缓存并自动重连
        if (!st.active) return;
        scheduleAuditReconnect(false);
      }
    }, { history: 1 });
    if (st.gen !== myGen) { // 订阅期间已被手动停止/被新连接替换：关闭刚拿到的句柄
      try { handle && handle.close && handle.close(); } catch (_) { /* 忽略 */ }
      return;
    }
    st.handle = handle;
    if (!st.active) { try { handle && handle.close && handle.close(); } catch (_) { /* 已被手动停止 */ } return; }
    // 连接成功：保留暂停标记与暂停缓冲（暂停期间断线重连不丢缓存）
    st.state = 'connected';
    renderAuditLiveUi();
  } catch (err) {
    if (st.gen !== myGen) return;
    st.handle = null;
    // 开启/重连失败同样保持开启意图，交给重连定时器重试
    st.state = 'error';
    renderAuditLiveUi();
    toast((isReconnect ? '审计实时流重连失败：' : '审计实时流开启失败：') + (err && err.message ? err.message : err), true);
    scheduleAuditReconnect(true);
  }
}
/* 手动开启审计实时流：清空暂停缓存与待执行重连，重新建立唯一连接 */
export async function startAuditLive() {
  const st = LOG_STATE.live;
  if (st.active) return;
  // 手动开启：清空暂停缓存与待执行重连，重新建立唯一连接
  if (st.reconnectTimer) { clearTimeout(st.reconnectTimer); st.reconnectTimer = null; }
  st.active = true; st.paused = false; st.pausedBuf = []; st.state = 'connected';
  renderAuditLiveUi();
  await connectAuditLive(false);
}

/* ---------- 审计条目 / 分组 / 空态 / 骨架 / 错误 HTML ---------- */
/* 审计行 → 中文结构化字段（时间/级别/功能/机器人/群/人员/动作/内容/结果/原文）。
 * 后端新协议直接给 module_label、actor、action、content、result；旧数据缺字段时按兜底映射翻译。 */
export function logAuditFields(r) {
  const src = r || {};
  const ts = logTsParts(src.ts);
  const lv = logLevel(src.level);
  const rawMod = logFieldText(src.module || src.category);
  const moduleLabel = logModuleLabel(rawMod || src.category, src.module_label);
  const rawMsg = logFieldText(src.message);
  const tr = logFieldText(src.content) ? null : logTranslateMessage(rawMod, rawMsg || src.text || '');
  const action = logActionLabel(src.action || src.op, src.action_label) || (tr ? tr.action : '') || '记录事件';
  let content = logFieldText(src.content) || (tr ? tr.content : '') || rawMsg || logFieldText(src.text) || '(无内容)';
  content = stripActionPrefix(action, content);
  const raw = rawMsg && rawMsg !== content ? rawMsg : '';
  const kv = [
    ['机器人', logFieldText(src.bot || src.bot_id), '⎔'],
    ['群', logFieldText(src.group_id || src.group), '▦'],
    ['人员', logFieldText(src.actor), '◉'],
  ].filter(([, v]) => v).map(([k, v, ic]) => ({ k, v, ic }));
  return {
    tsRaw: String(src.ts || ''), time: ts.time, lvClass: lv.cls,
    levelLabel: logLevelLabel(src.level, src.level_label),
    moduleRaw: rawMod || '-', moduleLabel, action, content,
    result: logResultLabel(src.result, src.result_label), kv, raw,
  };
}
// 单条审计记录：首行元信息（时间 / 级别胶囊 / 功能胶囊 / 机器人·群·人员键值胶囊 / 结果胶囊），
// 次行动作 + 中文内容（超长折叠），原文可展开（像 JSON 时用 jsonTree，否则等宽文本）。
export function logAuditItemHtml(r) {
  const f = logAuditFields(r);
  const kvs = f.kv.map(x => `<span class="audit-kv" title="${esc(x.k)}：${esc(x.v)}">`
    + `<span class="ak-ic" aria-hidden="true">${esc(x.ic || '·')}</span>`
    + `<span class="audit-k">${esc(x.k)}</span><span class="audit-v">${esc(x.v)}</span></span>`).join('');
  const lvTone = f.lvClass === 'err' ? 'err' : (f.lvClass === 'warn' ? 'warn' : 'info');
  return `<article class="audit-item lvl-${f.lvClass}${r && r.live ? ' is-live' : ''}">
    <div class="audit-meta">
      <time class="audit-time" title="${esc(f.tsRaw)}">${esc(f.time)}</time>
      ${pill(f.levelLabel, lvTone, { cls: 'audit-level' })}
      ${pill(f.moduleLabel, 'violet', { icon: '◈', dot: false, cls: 'audit-cat', title: `功能模块：${f.moduleLabel}${f.moduleRaw !== f.moduleLabel ? '（' + f.moduleRaw + '）' : ''}` })}
      ${kvs}
      ${f.result ? pill('结果 ' + f.result, resultTone(f.result), { icon: '✓', cls: 'audit-res' }) : ''}
    </div>
    <div class="audit-main">
      <span class="audit-action" title="操作：${esc(f.action)}">${esc(f.action)}</span>
      ${logMsgBlock(f.content, 'audit-msg')}
    </div>
    ${f.raw ? `<details class="log-raw"><summary>原始信息</summary>${rawBlock(f.raw, '原始信息')}</details>` : ''}
  </article>`;
}
// 审计列表按天分组：组内最新在前，日期组倒序；未知日期排最后。组头「删除当天」透传 YYYY-MM-DD 给后端。
export function logAuditGroupsHtml(rows, total) {
  const map = new Map();
  rows.forEach(r => { const d = logTsParts(r.ts).date; if (!map.has(d)) map.set(d, []); map.get(d).push(r); });
  const dates = [...map.keys()].sort((a, b) => a === '未知日期' ? 1 : b === '未知日期' ? -1 : (a < b ? 1 : a > b ? -1 : 0));
  const groups = dates.map(d => {
    const list = map.get(d).slice().sort((a, b) => {
      const ta = String(a.ts || ''), tb = String(b.ts || '');
      if (ta !== tb) return ta < tb ? 1 : -1;
      return Number(b.id || 0) - Number(a.id || 0);
    });
    const wd = logWeekday(d);
    // 只有能识别的日期才给「删除当天」：payload 的 date 必须是 YYYY-MM-DD 才能命中后端 substr(ts,1,10)
    const del = d === '未知日期' ? ''
      : `<button class="btn small ghost audit-del-day" type="button" data-del-date="${esc(d)}">删除当天</button>`;
    return `<details class="audit-group" open data-date="${esc(d)}">
      <summary class="audit-group-head">
        <span class="audit-caret" aria-hidden="true">▾</span>
        <span class="audit-date">${esc(d)}</span>${wd ? `<span class="audit-weekday">${wd}</span>` : ''}
        <span class="badge">${list.length} 条</span>${del}
      </summary>
      <div class="audit-entries">${list.map(logAuditItemHtml).join('')}</div>
    </details>`;
  }).join('');
  const note = total > rows.length
    ? `<div class="audit-note muted small">当前仅加载最近 ${rows.length} 条 / 共 ${total} 条，可用筛选或日期缩小范围。</div>` : '';
  return `<div class="audit-groups">${groups}</div>${note}`;
}
export function logAuditEmptyHtml() {
  const filtered = !!(LOG_STATE.level || LOG_STATE.category || LOG_STATE.q || LOG_STATE.date);
  if (filtered) {
    return '<div class="empty log-empty"><div>没有符合当前筛选条件的审计日志</div>'
      + '<button class="btn small ghost" type="button" data-audit-reset style="margin-top:10px">重置筛选</button></div>';
  }
  return '<div class="empty log-empty">暂无审计日志<div class="muted small" style="margin-top:6px">管理员操作发生后会被记录在这里</div></div>';
}
export function logAuditSkeletonHtml() {
  return `<div class="log-skel" aria-hidden="true">${'<span></span>'.repeat(6)}</div>`
    + '<p class="muted small" style="margin:0 0 10px;padding-left:10px">正在加载审计日志…</p>';
}
export function logAuditErrorHtml(msg) {
  return `<div class="log-error" role="alert"><b>审计日志加载失败</b><p class="muted small">${esc(msg || '未知错误')}</p>`
    + '<button class="btn small" type="button" data-audit-retry>重试</button></div>';
}

/* ---------- 运行诊断 HTML ---------- */
/* 运行日志 → 中文结构化字段：功能(module_label)/机器人/群/人员/动作(action_label)/内容(content)/结果(result_label)，
 * 原始 message 仅放「原始信息」折叠；旧格式条目缺字段时按兜底映射翻译。 */
export function logRunFields(r) {
  const src = r || {};
  const ts = logTsParts(src.ts || src.time || '');
  const lv = logLevel(src.level);
  const rawMod = logFieldText(src.module);
  const moduleLabel = logModuleLabel(rawMod, src.module_label);
  const rawMsg = logFieldText(src.message || src.msg);
  const tr = logFieldText(src.content) ? null : logTranslateMessage(rawMod, rawMsg || src.text || '');
  let action = logActionLabel(src.action || src.op, src.action_label) || (tr ? tr.action : '');
  let content = logFieldText(src.content) || (tr ? tr.content : '') || rawMsg || logFieldText(src.text) || '(空)';
  content = stripActionPrefix(action, content);
  const result = logResultLabel(src.result, src.result_label);
  const raw = rawMsg && rawMsg !== content && rawMsg !== action ? rawMsg : '';
  const summary = [action, content].filter(Boolean).join('：').replace(/\s+/g, ' ').trim() || '(空)';
  return {
    tsRaw: String(src.ts || src.time || ''), time: ts.time, lvClass: lv.cls, levelLabel: logLevelLabel(src.level, src.level_label),
    moduleLabel: (rawMod || logFieldText(src.module_label)) ? moduleLabel : '',
    bot: logFieldText(src.bot), group: logFieldText(src.group || src.group_id), actor: logFieldText(src.actor),
    action: action || '记录事件', content, result: result || '-', raw, summary,
  };
}
// 单条运行日志：默认单行中文摘要（时间 + 级别 + 功能 + 动作/内容截断），点击展开结构化字段，再点收起
export function logRunItemHtml(r, idx, open) {
  const f = logRunFields(r);
  const field = (k, v, ic) => (v ? `<div class="runlog-f"><span class="runlog-k">${ic ? `<span class="ak-ic" aria-hidden="true">${esc(ic)}</span>` : ''}${esc(k)}</span>`
    + `<span class="runlog-v">${esc(v)}</span></div>` : '');
  const lvTone = f.lvClass === 'err' ? 'err' : (f.lvClass === 'warn' ? 'warn' : 'info');
  return `<article class="runlog-item lvl-${f.lvClass}${open ? ' is-open' : ''}" data-run-idx="${idx}">
    <button class="runlog-sum" type="button" data-run-toggle aria-expanded="${open ? 'true' : 'false'}" title="点击展开完整日志">
      <time class="runlog-time" title="${esc(f.tsRaw)}">${esc(f.time)}</time>
      ${pill(f.levelLabel, lvTone)}
      ${f.moduleLabel ? pill(f.moduleLabel, 'violet', { icon: '◈', dot: false, cls: 'runlog-mod', title: '功能：' + f.moduleLabel }) : ''}
      <span class="runlog-snippet">${esc(f.summary)}</span>
      <span class="runlog-caret" aria-hidden="true">▾</span>
    </button>
    <div class="runlog-full"${open ? '' : ' hidden'}>
      <div class="runlog-fields">
        ${field('功能', f.moduleLabel, '◈')}${field('机器人', f.bot, '⎔')}${field('群', f.group, '▦')}${field('人员', f.actor, '◉')}${field('动作', f.action, '➜')}${field('结果', f.result, '✓')}
      </div>
      <div class="runlog-content"><span class="runlog-k">内容</span>`
    + `<div class="runlog-msg">${esc(f.content)}</div></div>
      ${f.raw ? `<details class="log-raw"><summary>原始信息</summary>${rawBlock(f.raw, '原始信息')}</details>` : ''}
    </div>
  </article>`;
}
export function logRunLevelOptionsHtml(cur) {
  const val = String(cur || 'ALL').toUpperCase();
  return [['ALL', '全部级别'], ['DEBUG', '调试'], ['INFO', '信息'], ['WARN', '警告'], ['ERROR', '错误']]
    .map(([v, t]) => `<option value="${v}" ${v === val ? 'selected' : ''}>${t}</option>`).join('');
}

/* ---------- 审计日志加载（主区域）：GET audit_log?limit=&level=&category=&q=&date= → {audit,total} ---------- */
export async function loadLogsAudit(opts = {}) {
  const box = $('#auditBody'); if (!box) return;
  const silent = !!opts.silent;
  const seq = (loadLogsAudit._seq = (loadLogsAudit._seq || 0) + 1);
  const countEl = $('#auditCount');
  // 加载期间实时事件先进待处理缓冲，避免被随后返回的基线覆盖丢失
  LOG_STATE.audit.loaded = false;
  if (!silent) { box.setAttribute('aria-busy', 'true'); box.innerHTML = logAuditSkeletonHtml(); }
  const params = { limit: 300 };
  if (LOG_STATE.level) params.level = LOG_STATE.level;
  if (LOG_STATE.category) params.category = LOG_STATE.category;
  if (LOG_STATE.q) params.q = LOG_STATE.q;
  if (LOG_STATE.date) params.date = LOG_STATE.date;
  try {
    const r = await apiGet('audit_log', params);
    if (seq !== loadLogsAudit._seq || !$('#auditBody')) return;
    const rows = Array.isArray(r.audit) ? r.audit : [];
    const total = Number.isFinite(Number(r.total)) ? Number(r.total) : rows.length;
    let added = false;
    rows.forEach(x => {
      const c = String(x.category || x.module || '').trim();
      if (c && !LOG_STATE.cats.has(c)) { LOG_STATE.cats.add(c); added = true; }
      if (registerLogCategoryLabel(c, x.module_label)) added = true;
    });
    if (added) syncLogCategoryOptions();
    // 服务端结果作为基线 + 去重键：未筛选时保留尚未进入基线的实时增量（切页/刷新不丢不重），
    // 筛选态只展示服务端筛选结果，避免未筛选的实时条目混入。
    // 静默轮询：数据没变化就不重建 DOM，避免打断展开/滚动
    if (silent) {
      const oldKeys = (LOG_STATE.audit.rows || []).slice(0, 300).map(auditRowKey).join('|');
      const newKeys = rows.slice(0, 300).map(auditRowKey).join('|');
      if (oldKeys === newKeys && Number(LOG_STATE.audit.total || 0) === Number(total) && !LOG_STATE.audit.live.length) {
        LOG_STATE.audit.loaded = true; box.setAttribute('aria-busy', 'false'); return;
      }
    }
    LOG_STATE.audit.rows = rows;
    LOG_STATE.audit.total = total;
    LOG_STATE.audit.newCount = 0;
    LOG_STATE.audit.seen = new Set(rows.map(auditRowKey));
    LOG_STATE.audit.live = auditIsFiltered()
      ? []
      : LOG_STATE.audit.live.filter(r => !LOG_STATE.audit.seen.has(auditRowKey(r)));
    LOG_STATE.audit.live.forEach(r => LOG_STATE.audit.seen.add(auditRowKey(r)));
    LOG_STATE.audit.loaded = true;
    renderAuditFromState();
    renderAuditLiveUi();
    // 补放非日志页/加载期间收到的审计事件（回到日志页不丢失）
    flushAuditLivePending();
  } catch (e) {
    if (seq !== loadLogsAudit._seq || !$('#auditBody')) return;
    LOG_STATE.audit.loaded = false;
    if (countEl) countEl.textContent = '加载失败';
    box.innerHTML = logAuditErrorHtml(e && e.message ? e.message : e);
    applyAuditBanner();
  } finally {
    if (box.isConnected) box.removeAttribute('aria-busy');
  }
}

/* ---------- 运行诊断（折叠区）：GET logs?limit=N 静态查询 + 前端过滤，不做 SSE ---------- */
export function runFilteredRows() {
  const st = LOG_STATE.run;
  const lv = String(st.level || 'ALL').toUpperCase();
  const kw = String(st.q || '').trim().toLowerCase();
  const out = [];
  st.rows.forEach((r, idx) => {
    const norm = logLevel(r.level).raw;
    if (lv && lv !== 'ALL' && norm !== lv) return;
    if (st.onlyErr && !(norm === 'WARN' || norm === 'ERROR' || norm === 'CRIT' || norm === 'CRITICAL')) return;
    if (kw) {
      // 关键词覆盖中文字段（功能/动作/内容/结果/人员/群/机器人）与原始 message，中英都能搜到
      const text = [r.text, r.module_label, r.module, r.action_label, r.action, r.content, r.result_label,
        r.result, r.actor, r.bot, r.group, r.group_id, r.message, r.msg].map(v => String(v == null ? '' : v)).join(' ').toLowerCase();
      if (text.indexOf(kw) < 0) return;
    }
    out.push({ r, idx });
  });
  return out;
}
export function renderRunLogList() {
  const box = $('#runlogBody'); if (!box) return;
  const st = LOG_STATE.run;
  if (!st.loaded) return;
  const countEl = $('#runlogCount');
  const items = runFilteredRows();
  const filtering = String(st.level || 'ALL').toUpperCase() !== 'ALL' || !!String(st.q || '').trim() || !!st.onlyErr;
  if (countEl) countEl.textContent = filtering ? `显示 ${items.length} / 已加载 ${st.rows.length} 条` : `已加载 ${st.rows.length} 条`;
  if (!st.rows.length) { box.innerHTML = '<div class="empty log-empty">暂无运行日志</div>'; return; }
  if (!items.length) {
    box.innerHTML = '<div class="empty log-empty"><div>没有符合当前筛选条件的运行日志</div>'
      + '<button class="btn small ghost" type="button" data-run-reset style="margin-top:10px">重置筛选</button></div>';
    return;
  }
  box.innerHTML = items.map(({ r, idx }) => logRunItemHtml(r, idx, st.open.has(idx))).join('');
}
export function syncRunOnlyErrBtn() {
  const btn = $('#runOnlyErr'); if (!btn) return;
  const on = !!LOG_STATE.run.onlyErr;
  btn.setAttribute('aria-pressed', on ? 'true' : 'false');
  btn.classList.toggle('is-on', on);
  btn.textContent = on ? '仅异常：开' : '仅异常 (WARN/ERROR)';
}
export function resetRunFilters() {
  const st = LOG_STATE.run;
  st.level = 'ALL'; st.q = ''; st.onlyErr = false;
  if ($('#runLevel')) $('#runLevel').value = 'ALL';
  if ($('#runQ')) $('#runQ').value = '';
  syncRunOnlyErrBtn();
  renderRunLogList();
}
// 运行日志加载：GET logs?limit=N → {logs:[...]}；limit 由输入框或“加载更多”递增
export async function loadLogsRuntime(limit, opts = {}) {
  const box = $('#runlogBody'); if (!box) return;
  const silent = !!opts.silent;
  const st = LOG_STATE.run;
  const countEl = $('#runlogCount');
  if (limit != null && Number.isFinite(Number(limit)) && Number(limit) > 0) {
    st.limit = Math.max(20, Math.min(500, Math.round(Number(limit))));
  }
  if ($('#runLimit')) $('#runLimit').value = String(st.limit);
  const seq = (loadLogsRuntime._seq = (loadLogsRuntime._seq || 0) + 1);
  if (!silent) { box.innerHTML = `<div class="log-skel" aria-hidden="true">${'<span></span>'.repeat(4)}</div>`; if (countEl && !st.loaded) countEl.textContent = '加载中…'; }
  try {
    const r = await apiGet('logs', { limit: st.limit });
    if (seq !== loadLogsRuntime._seq || !$('#runlogBody')) return;
    const rows = (Array.isArray(r.logs) ? r.logs : []).slice()
      .sort((a, b) => String(b.ts || '').localeCompare(String(a.ts || '')));
    const newSig = rows.length + '|' + rows.slice(0, 10).map(x => String(x.ts || '') + String(x.message || '')).join('|');
    if (silent && st._sig === newSig) { st.loaded = true; return; }
    st._sig = newSig;
    st.rows = rows; st.loaded = true;
    if (!silent) st.open = new Set();
    renderRunLogList();
    syncRunOnlyErrBtn();
  } catch (e) {
    if (seq !== loadLogsRuntime._seq || !$('#runlogBody')) return;
    if (countEl) countEl.textContent = '加载失败';
    box.innerHTML = `<div class="log-error" role="alert"><b>运行日志加载失败</b><p class="muted small">${esc(e && e.message ? e.message : e)}</p>`
      + '<button class="btn small" type="button" data-runlog-retry>重试</button></div>';
  }
}
// 每日日志文件列表：运行诊断最下方 details，展开时按需 GET logs/files → {files:[{name,size,mtime}]}
export async function loadLogsFiles() {
  const list = $('#logFileList'); if (!list) return;
  const countEl = $('#logFileCount');
  list.innerHTML = '<span class="muted small">加载中…</span>';
  try {
    const r = await apiGet('logs/files');
    if (!$('#logFileList')) return;
    const files = Array.isArray(r.files) ? r.files : [];
    if (countEl) countEl.textContent = files.length ? `(${files.length})` : '（无）';
    list.innerHTML = files.length ? files.map(f => {
      const name = typeof f === 'string' ? f : String(f.name || '');
      const size = (typeof f === 'object' && f && f.size != null) ? ` · ${(Number(f.size) / 1024).toFixed(1)} KB` : '';
      return `<button class="btn small ghost logfile-btn" type="button" data-log-file="${esc(name)}" title="查看 ${esc(name)}">${esc(name)}`
        + `<span class="logfile-size">${esc(size)}</span></button>`;
    }).join('') : '<span class="muted small">暂无日志文件</span>';
    loadLogsFiles._loaded = true;
  } catch (e) {
    if (!$('#logFileList')) return;
    loadLogsFiles._loaded = false;
    if (countEl) countEl.textContent = '(加载失败)';
    list.innerHTML = `<span class="muted small">日志文件列表加载失败：${esc(e && e.message ? e.message : e)}</span>`
      + '<button class="btn small ghost" type="button" data-files-retry style="margin-left:6px">重试</button>';
  }
}


/* 日志页自动刷新：审计列表（未开 SSE 时 5 秒静默轮询）+ 运行诊断展开时 3 秒刷新；离页清理 */
let _logAutoTimers = [];
export function stopLogsAutoRefresh() {
  _logAutoTimers.forEach(t => { try { clearInterval(t); } catch (_) {} });
  _logAutoTimers = [];
}
export function startLogsAutoRefresh() {
  stopLogsAutoRefresh();
  const auditTimer = setInterval(() => {
    try {
      if (!document.querySelector('#auditBody') || document.visibilityState !== 'visible') return;
      if (LOG_STATE.live && LOG_STATE.live.active) return; // SSE 已开：由 SSE 增量更新
      const ae = document.activeElement;
      if (ae && ae.closest && ae.closest('.logs-toolbar, .logs-filter-bar, .log-filter')) return;
      loadLogsAudit({ silent: true });
    } catch (_) {}
  }, 5000);
  const runTimer = setInterval(() => {
    try {
      const p = document.querySelector('#runDiagPanel');
      if (!p || !p.open || document.visibilityState !== 'visible' || !document.querySelector('#runlogBody')) return;
      loadLogsRuntime(LOG_STATE.run.limit, { silent: true });
    } catch (_) {}
  }, 3000);
  _logAutoTimers = [auditTimer, runTimer];
}
