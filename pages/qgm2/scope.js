/* scope.js —— 作用域可视化层：当前群读取、作用域徽标模型、顶栏/页标题作用域 DOM、区块作用域标签与分组。
 * 依赖方向：state.js（S/SCOPE_CFG/TPL_STATE）→ ui.js（esc/shortId）→ 本文件；不反向依赖任何页面模块，
 * 因此各页面、app.js 都可安全引用，不会形成循环依赖。
 */
import { S, SCOPE_CFG, TPL_STATE } from './state.js';
import { $, esc, shortId } from './ui.js';

/* 模板作用域短文案（与 templates.js 的 TPL_SCOPE_SHORT 保持一致；此处内联避免 scope↔templates 循环依赖） */
const TPL_SCOPE_SHORT = { builtin: '内置', global: '全局自定义', group: '本群自定义' };
/* 当前选中的模板行（模板页作用域徽标会附加“本模板：xx”层级说明） */
function tplRow() { return TPL_STATE.list.find(t => t.key === TPL_STATE.key) || null; }

/* 当前群记录（按顶部 groupId 在 groups 中查找） */
export function activeGroup() {
  return (S.groups || []).find(g => g.group_id === S.groupId) || null;
}
/* 当前群展示名：别名 > 远端群名 > 短 id > group_id */
export function activeGroupName() {
  const g = activeGroup();
  if (!g) return '未选择群';
  return String(g.alias || g.remote_name || shortId(g.raw_group_id || g.group_id) || g.group_id);
}
// 群作用域展示名：群名 + 短 id（没有群名时退化为短 id，避免同一行出现两个相同文本）
export function groupScopeText() {
  const g = activeGroup();
  if (!g) return '未选择群';
  const name = activeGroupName();
  const sid = shortId(g.raw_group_id || g.group_id || '');
  return sid && sid !== name ? `${name} · ${sid}` : name;
}
/* 机器人作用域展示名（platform_id 维度，自动审批页使用）：未选择时给出明确文案 */
export function botScopeText() {
  return S.botId ? String(S.botId) : '未选择机器人';
}

/* 作用域模型：tone（配色语义）+ short（徽标文案）+ title（无障碍/悬浮解释） */
export function scopeChipModel() {
  const cfg = SCOPE_CFG[S.page] || SCOPE_CFG.overview;
  if (cfg.kind === 'group') {
    return {
      tone: 'group', short: '当前群 · ' + groupScopeText(),
      title: '本页只作用于当前群，随顶部「当前群」切换',
    };
  }
  if (cfg.kind === 'bot') {
    return {
      tone: 'bot', short: '当前机器人 · ' + botScopeText(),
      title: cfg.chipTitle || '本页只作用于当前机器人（platform_id），随顶部「机器人」切换',
    };
  }
  if (cfg.kind === 'global+group') {
    // 允许页面自定义简短徽标（设置总览：「全局 + 当前群」），不走通知模板的层级附加文案
    if (cfg.chipShort) return { tone: 'mixed', short: cfg.chipShort, title: cfg.chipTitle || '全局 + 当前群' };
    // 通知模板：页面级是「全局默认 + 当前群覆盖」，再附上当前所选模板的生效层级（后端 scope 字段）
    const row = tplRow();
    const extra = row ? ' · 本模板：' + (TPL_SCOPE_SHORT[row.scope] || '内置') : '';
    return { tone: 'mixed', short: '全局默认 + 当前群覆盖' + extra, title: cfg.chipTitle };
  }
  return { tone: 'global', short: '全局（全部群）', title: cfg.chipTitle || '全局作用域：不随机器人/群选择变化' };
}

/* 把作用域契约落到 DOM：顶部作用域条 + 选择器显隐 + 页标题旁徽标
 * 说明：只改顶部控件和 page-title 内的 .scope-chip（不重建 page-title 元素），
 * 因此模板页点选模板只重绘右栏时，标题与徽标节点保持稳定。 */
export function applyScopeChrome() {
  const cfg = SCOPE_CFG[S.page] || SCOPE_CFG.overview;
  const m = scopeChipModel();
  const bar = $('#scopeBar');
  if (bar) {
    bar.dataset.tone = m.tone;
    bar.title = m.title;
    bar.innerHTML = `<span class="sc-dot" aria-hidden="true"></span><span class="sc-k">作用域：</span><span class="sc-v">${esc(m.short)}</span>`;
  }
  const botBox = $('#botBox'); if (botBox) botBox.classList.toggle('hidden', !cfg.showBot);
  const groupBox = $('#groupBox'); if (groupBox) groupBox.classList.toggle('hidden', !cfg.showGroup);
  const gl = $('#groupLabel'); if (gl) gl.textContent = cfg.groupLabel || '当前群';
  const botSel = $('#botSel'), groupSel = $('#groupSel');
  if (botSel) {
    botSel.disabled = !cfg.showBot;
    botSel.title = cfg.showBot ? '切换当前机器人（platform_id 维度）' : '本页为全局或群作用域，机器人选择不影响本页数据';
  }
  if (botBox) botBox.title = cfg.showBot ? '切换当前机器人（platform_id 维度）' : '本页为全局或群作用域，机器人选择不影响本页数据';
  if (groupSel) {
    groupSel.disabled = !cfg.showGroup;
    groupSel.title = cfg.showGroup
      ? ((cfg.groupLabel && cfg.groupLabel !== '当前群') ? `「${cfg.groupLabel}」只切换本页标注为当前群的区块` : '切换当前群（本页群作用域区块随之切换）')
      : '本页为全局作用域，群选择不影响本页数据';
  }
  if (groupBox) {
    groupBox.title = !cfg.showGroup
      ? '本页为全局作用域，群选择不影响本页数据'
      : (cfg.groupLabel && cfg.groupLabel !== '当前群'
        ? `「${cfg.groupLabel}」切换只影响本页标注为当前群的区块` : '切换当前群（本页群作用域区块随之切换）');
  }
  const pt = $('#view .page-title');
  if (pt) {
    let chip = pt.querySelector('.scope-chip');
    if (!chip) { chip = document.createElement('span'); chip.className = 'scope-chip'; pt.appendChild(chip); }
    chip.dataset.tone = m.tone;
    chip.title = m.title;
    chip.innerHTML = `<span class="sc-dot" aria-hidden="true"></span><span class="sc-k">作用域：</span><span class="sc-v">${esc(m.short)}</span>`;
    // 内容页小型作用域提示条：贴在 page-title 下方，随页面重建
    let hint = $('#view .page-scope-hint');
    if (!hint) {
      hint = document.createElement('div');
      hint.className = 'page-scope-hint';
      hint.id = 'pageScopeHint';
      pt.insertAdjacentElement('afterend', hint);
    }
    const hintTone = cfg.kind === 'global+group' ? 'mixed'
      : (cfg.kind === 'group' ? 'group' : (cfg.kind === 'bot' ? 'bot' : 'global'));
    hint.dataset.tone = hintTone;
    hint.title = m.title;
    hint.innerHTML = `${scopeTag(hintTone, cfg.hint || m.short, m.title)}<span class="muted small">${esc(m.title)}</span>`;
  }
}

/* 区块内的小作用域标签（.scope-tag）：data-tone 与顶部徽标同一套配色语义 */
export function scopeTag(tone, text, title) {
  return `<span class="scope-tag" data-tone="${esc(tone)}"${title ? ` title="${esc(title)}"` : ''}>${esc(text)}</span>`;
}

/* 区块作用域分组头：把“这一组区块属于谁（全局/当前群/当前机器人）”写清楚
 * scope: 语义标识（global/group/bot/danger）｜tagText: 标签文字｜title: 区块标题｜desc: 一句职责/作用域说明 */
export function scopeSection(scope, tagText, title, desc, body, extraHead = '') {
  return `<section class="scope-section" data-scope="${esc(scope)}">
      <div class="scope-section-head">
        ${scopeTag(scope, tagText, desc)}
        <b class="scope-section-title">${esc(title || '')}</b>
        ${desc ? `<span class="muted small scope-section-desc">${esc(desc)}</span>` : ''}
        ${extraHead}
      </div>
      ${body}
    </section>`;
}
