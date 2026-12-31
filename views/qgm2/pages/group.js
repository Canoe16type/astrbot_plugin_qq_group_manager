/* pages/group.js —— 群管理页（当前群作用域）。
 * 职责：当前群的基础信息（只读）、群别名修改、群记录清理（危险区折叠 + 二次确认）。
 * 所有读写只针对顶部选中的「当前群」（S.groupId），不涉及其他群、不涉及全局设置。
 *
 * 使用的真实接口与字段（全部来自 qgm2/interfaces/astrbot/web_handlers.py，不猜接口/字段）：
 *  - GET  groups → {groups:[{group_id, alias, remote_name, enabled, platform_id, raw_group_id, updated_at}]}
 *      （web_groups_get 直接返回 store.list_groups() 的 groups 表行，页面按当前 group_id 取对应行）
 *  - GET  group/context?group_id → {context:{group_id, alias, enabled(bool), platform_id,
 *         members:{active,left,total}, settings_count, templates_available}}
 *  - POST group/rename {group_id, alias} → {group}（web_group_rename：alias 最长 120 字符，空串=清空别名）
 *  - POST group/purge {group_id, confirm:true} → {counts:{表名:删除条数}}（后端校验 confirm 必须为 true；
 *        会删除 group_settings/members/rules/join_requests/verdicts/penalties/appeals/evidence/
 *        daily_traffic/templates/admins 里该群的数据，并删除 groups 群记录本身）
 *
 * 后端缺口（不伪造）：store.set_group_enabled() 只存在于仓储层（由群事件调用），
 *  Web 层没有暴露「启用/禁用群记录」的路由，因此本页只读展示 enabled 状态，不提供开关。
 *  - GET  group/info?group_id → 手动拉取 QQ 群信息并保存群名/群主（页面「拉取群信息」按钮使用）
 *  - POST group/refresh_name {group_id} → 刷新远端群名（兼容旧接口保留）
 *  - GET  admins?group_id → {admins:[{user_id, role, implicit}], owner_openid} 本群管理员提醒名单（含群主默认项）
 *  - POST admins/add {group_id, user_id, role} / admins/remove {group_id, user_id} 添加/移除登记管理员
 *
 * 约定：写操作全部页面内 uiConfirm + withPending 防重 + toast + 刷新；清理在折叠的 danger-zone 里；
 *      加载态 / 错误重试在本页内闭环；不反向 import app.js（跳转/重绘只用 ctx）。
 * 契约：export async function render(v, ctx)。
 */
import { apiGet, apiPost } from '../api.js';
import {
  $, esc, fmtTime, shortId, badge, loadingBlock, errorBlock, withPending,
  preBlock, toast, uiConfirm, kvGrid, dangerFold, noGroup, pill, copyBtn, jsonTree,
} from '../ui.js';
import { S } from '../state.js';
import { groupScopeText, scopeSection, scopeTag } from '../scope.js';

/* 页面模块级状态：最近一次成功清理的结果（换群/刷新后仍能在本页看到影响明细） */
const GRP = { purge: null, gid: '', alias: '' };

/* 从 groups 行 + group/context 组装基础信息网格；缺哪边就只展示已有字段，不编造 */
function infoHtml(gid, row, context, groupsErr, ctxErr) {
  const alias = context ? String(context.alias || '') : (row ? String(row.alias || '') : '');
  const enabled = context && context.enabled !== undefined
    ? !!context.enabled
    : (row && row.enabled !== undefined && row.enabled !== null ? !!Number(row.enabled) : null);
  const pid = String((context && context.platform_id) || (row && row.platform_id) || '');
  const raw = String((row && (row.raw_group_id || row.group_id)) || gid);
  const members = (context && context.members) || null;
  const warn = (groupsErr || ctxErr)
    ? `<div class="muted small" style="margin-bottom:8px">部分接口不可用：${esc([
        groupsErr ? 'GET groups：' + groupsErr : '',
        ctxErr ? 'GET group/context：' + ctxErr : '',
      ].filter(Boolean).join('；'))}（下面只展示已成功读取的字段）</div>`
    : '';
  return `${warn}${kvGrid([
    { k: '群 ID（group_id）', v: gid, mono: true, wrap: true },
    { k: '短 ID', v: shortId(raw), icon: '#' },
    { k: '原始群号（raw_group_id）', v: row ? String(row.raw_group_id || '') : '', mono: true },
    { k: '别名（alias）', v: alias || '（未设置）', icon: '✎' },
    { k: '远端群名（remote_name）', v: row ? String(row.remote_name || '') : '' },
    { k: '群主 openid（owner_openid）', v: (row && row.owner_openid) ? String(row.owner_openid) : '（未保存，点下方「拉取群信息」）', mono: true, wrap: true },
    { k: '平台（platform_id）', v: pid, mono: true, wrap: true },
    { k: '启用状态（enabled）', html: enabled === null ? '—' : badge(enabled ? '启用中' : '已禁用', enabled ? 'ok' : 'warn') },
    { k: '群记录更新时间（updated_at）', v: row && row.updated_at ? fmtTime(row.updated_at) : '' },
    { k: '成员（在群 / 已退群 / 合计）', v: members ? `${members.active ?? 0} / ${members.left ?? 0} / ${members.total ?? 0}` : '' },
    { k: '群设置项数（settings_count）', v: context ? String(context.settings_count ?? 0) : '' },
    { k: '可用模板数（templates_available）', v: context ? String(context.templates_available ?? 0) : '' },
  ])}
  <div class="row" style="margin:10px 0 0">
    <button type="button" class="btn small primary" id="grpFetchInfo">拉取群信息（群名/群主）</button>
    ${copyBtn(gid, '复制 group_id', 'small ghost', '复制群 group_id')}
    ${raw && raw !== gid ? copyBtn(raw, '复制原始群号', 'small ghost', '复制原始群号') : ''}
    ${pid ? copyBtn(pid, '复制 platform_id', 'small ghost', '复制平台 platform_id') : ''}
    ${members ? pill(`成员合计 ${members.total ?? 0}`, 'info', { icon: '◎' }) : ''}
    ${context ? pill(`群设置 ${context.settings_count ?? 0} 项`, 'info', { icon: '⚙' }) : ''}
    ${context ? pill(`可用模板 ${context.templates_available ?? 0} 个`, 'info', { icon: '✉' }) : ''}
  </div>
  <p class="muted small" style="margin:10px 0 0">字段来源：GET groups 的 groups 表行 + GET group/context；点击「拉取群信息」调用 GET group/info 手动同步 QQ 群名与群主 openid（新群首次入库自动拉取一次，之后仅手动刷新才更新）。</p>`;
}

/* 取值：从 GET groups 里找到当前群的记录行 */
function pickRow(groups, gid) {
  return (groups || []).find(g => g.group_id === gid) || null;
}

export async function render(v, ctx) {
  const gid = String(S.groupId || '');
  if (!gid) return noGroup(v, '群管理', '仅当前群：本群基础信息 / 群别名修改 / 清理本群数据');
  const scopeText = groupScopeText();
  const purge = GRP.purge && GRP.purge.gid === gid ? GRP.purge : null;
  v.innerHTML = `<div class="page-title"><h2>群管理</h2><p>仅当前群：群记录信息、群别名修改与清理本群数据（不涉及其他群）</p></div>
    ${scopeSection('group', '当前群', `群管理 · ${scopeText}`,
      '本页所有读写都针对当前群，随顶部「当前群」切换', `
      <div class="panel">
        <h3>本群基础信息 ${scopeTag('group', '仅当前群')}</h3>
        <div id="grpInfo">${loadingBlock('本群信息加载中…')}</div>
      </div>
      <div class="panel">
        <h3>本群管理员 / 提醒名单 ${scopeTag('group', '仅当前群')}</h3>
        <p class="muted small" style="margin-top:0">用于退群 / 重新入群 / 举报等管理员提醒；默认包含群主（来自群信息的 owner_openid），可另外登记管理员。也可在「入群审批」页查看。</p>
        <div class="row">
          <input id="grpAdminUid" placeholder="管理员 openid" style="flex:1;min-width:180px" aria-label="管理员 openid" autocomplete="off">
          <button class="btn small" id="grpAdminAdd" type="button">添加管理员</button>
        </div>
        <div id="grpAdminList" class="admin-chips muted small">加载中…</div>
      </div>
      <div class="panel">
        <h3>修改群别名 ${scopeTag('group', '仅当前群')}</h3>
        <div class="grp-alias-row">
          <input id="grpAlias" type="text" maxlength="120" placeholder="输入群别名（留空保存 = 清空别名）" autocomplete="off" aria-label="群别名">
          <button class="btn small" type="button" id="grpAliasSave">保存别名</button>
        </div>
        <p class="muted small">POST group/rename {group_id, alias}：别名只影响控制台与通知展示，不修改 QQ 侧群名（remote_name）。</p>
      </div>`)}
    ${scopeSection('danger', '危险操作', '清理本群数据',
      'POST group/purge {group_id, confirm:true}：删除本群全部业务数据与群记录本身，不可恢复', `
      <div class="panel">
        ${dangerFold('清理本群全部数据（不可恢复，点击展开）', `
          <div class="muted small">将删除本群在 group_settings / members / rules / join_requests / verdicts / penalties / appeals / evidence / daily_traffic / templates / admins 中的全部记录，并删除 groups 里的群记录本身；其他群数据不受影响。</div>
          <div class="row" style="margin:0">
            <button class="btn danger small" type="button" id="grpPurge">清理本群全部数据</button>
            <span class="muted small">载荷：{group_id, confirm:true}（后端校验 confirm 必须为 true）</span>
          </div>`)}
        <div id="grpPurgeOut">${purge ? purgeResultHtml(purge) : ''}</div>
      </div>`)}`;

  // 本群管理员提醒名单：群主默认项 + 已登记管理员
  async function loadGrpAdmins() {
    const box = $('#grpAdminList');
    if (!box) return;
    try {
      const r = await apiGet('admins', { group_id: gid });
      const rows = Array.isArray(r.admins) ? r.admins : [];
      box.innerHTML = rows.length ? rows.map(a => {
        const role = String(a.role || 'admin');
        const isOwner = role === 'owner' || a.implicit;
        return `<span class="admin-chip">${pill(isOwner ? '群主' : (role === 'admin' ? '管理员' : role), isOwner ? 'violet' : 'info')}`
          + `<span class="ac-id wrap-any" title="${esc(a.user_id)}">${esc(a.user_id || '-')}</span>`
          + (isOwner ? '<span class="muted small">默认 · 来自群信息</span>' : `<button class="btn small danger" type="button" data-grp-admin-rm="${esc(a.user_id)}" aria-label="移除管理员 ${esc(a.user_id)}">×</button>`)
          + '</span>';
      }).join('') : '暂无管理员提醒名单';
    } catch (e) { box.textContent = '加载失败：' + (e.message || '请求失败'); }
  }
  $('#grpAdminList')?.addEventListener('click', async (e) => {
    const b = e.target.closest('[data-grp-admin-rm]');
    if (!b) return;
    if (!await uiConfirm(`确认从本群管理员提醒名单移除 ${b.dataset.grpAdminRm}？`)) return;
    try { await withPending(b, async () => { await apiPost('admins/remove', { group_id: gid, user_id: b.dataset.grpAdminRm }); toast('已移除'); await loadGrpAdmins(); }); }
    catch (err) { toast(err.message || '移除失败', true); }
  });
  $('#grpAdminAdd')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget; const uid = $('#grpAdminUid').value.trim();
    if (!uid) return toast('请输入管理员 openid', true);
    try { await withPending(btn, async () => { await apiPost('admins/add', { group_id: gid, user_id: uid, role: 'admin' }); toast('已添加'); $('#grpAdminUid').value = ''; await loadGrpAdmins(); }); }
    catch (err) { toast(err.message || '添加失败', true); }
  });

  // 基础信息按接口各自成败渲染：两边都失败才给重试块
  async function loadInfo() {
    const box = $('#grpInfo');
    if (!box) return;
    box.innerHTML = loadingBlock('本群信息加载中…');
    const [gr, cx] = await Promise.allSettled([apiGet('groups'), apiGet('group/context', { group_id: gid })]);
    const groupsErr = gr.status === 'rejected' ? ((gr.reason && gr.reason.message) || '请求失败') : '';
    const ctxErr = cx.status === 'rejected' ? ((cx.reason && cx.reason.message) || '请求失败') : '';
    if (groupsErr && ctxErr) {
      box.innerHTML = errorBlock(`本群信息加载失败：${ctxErr}`, 'data-grp-retry="info"');
      return;
    }
    const row = gr.status === 'fulfilled' ? pickRow(gr.value.groups || [], gid) : null;
    const context = cx.status === 'fulfilled' ? (cx.value.context || null) : null;
    box.innerHTML = infoHtml(gid, row, context, groupsErr, ctxErr);
    // 记录后端真实 alias：保存时的"是否改动"判断以此为准（不依赖顶部群列表是否已同步）
    GRP.gid = gid;
    GRP.alias = context ? String(context.alias || '') : (row ? String(row.alias || '') : '');
    const input = $('#grpAlias');
    // 用户正在输入时不覆盖；否则回填真实 alias
    if (input && document.activeElement !== input) input.value = GRP.alias;
  }

  $('#grpInfo')?.addEventListener('click', async (e) => {
    if (e.target.closest('[data-grp-retry="info"]')) { loadInfo(); return; }
    const fetchBtn = e.target.closest('#grpFetchInfo');
    if (fetchBtn) {
      await withPending(fetchBtn, async () => {
        try {
          const r = await apiGet('group/info', { group_id: gid });
          const nm = (r && r.data && (r.data.group_name || r.data.name)) || r.group_name || '';
          const ow = (r && r.owner_openid) || '';
          toast(`群信息已同步：${nm || '群名未返回'}${ow ? '，群主已更新' : ''}`);
          await render(v, ctx);
        } catch (err) { toast(err.message || '拉取群信息失败', true); }
      }, '拉取中…');
    }
  });

  /* 保存别名：uiConfirm 展示变更前后 → withPending → POST group/rename → 刷新（顶栏群名一起更新） */
  $('#grpAliasSave')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    const input = $('#grpAlias');
    const next = (input?.value || '').trim();
    const curRow = (S.groups || []).find(g => g.group_id === gid);
    const cur = GRP.gid === gid ? GRP.alias : String((curRow && curRow.alias) || '');
    if (next === cur) return toast('别名未改动');
    if (next.length > 120) return toast('别名最长 120 个字符（后端会截断）', true);
    const ok = await uiConfirm(
      next ? `确认把本群别名从「${cur || '（未设置）'}」改为「${next}」？\nPOST group/rename {group_id, alias}`
        : `确认清空本群别名（原别名「${cur || '（未设置）'}」）？\nPOST group/rename {group_id, alias:''}`,
      '修改群别名', '确认保存', '取消');
    if (!ok) return;
    await withPending(btn, async () => {
      try {
        const r = await apiPost('group/rename', { group_id: gid, alias: next });
        const saved = (r.group && r.group.alias) !== undefined ? String(r.group.alias || '') : next;
        // 同步本地群列表里的别名，顶栏「当前群」选择器刷新后立刻显示新别名
        if (curRow) curRow.alias = saved;
        toast('群别名已保存');
        if (ctx && ctx.renderPage) await ctx.renderPage(); else await loadInfo();
      } catch (err) { toast(err.message, true); }
    }, '保存中…');
  });

  /* 清理本群数据：危险区折叠 + uiConfirm + confirm:true → 提示影响 → 刷新/导航 */
  $('#grpPurge')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    const name = groupScopeText();
    const ok = await uiConfirm(
      `确认清理本群「${name}」的全部数据？\n会删除本群的群设置 / 成员档案 / 群规 / 入群申请 / 判定记录 / 处罚记录 / 申诉 / 图片证据 / 日流量 / 本群模板 / 管理员名单，并删除群记录本身；其他群不受影响，且该操作不可恢复。`,
      '清理本群数据', '确认清理', '取消');
    if (!ok) return;
    await withPending(btn, async () => {
      try {
        const r = await apiPost('group/purge', { group_id: gid, confirm: true });
        const counts = r.counts || {};
        const total = Object.values(counts).reduce((a, n) => a + (Number(n) || 0), 0);
        const parts = Object.entries(counts).filter(([, n]) => Number(n) > 0).map(([k, n]) => `${k} ${n}`);
        const impact = `已清理本群数据（共 ${total} 条）：` + (parts.length ? parts.join(' · ') : '无可删除的记录');
        GRP.purge = { gid, counts, total };
        // 后端 purge 会连 groups 群记录一起删除：重新拉群列表，当前群/当前机器人都失效时切到可用项并回到总览
        let stillExists = true;
        try {
          const gr = await apiGet('groups');
          S.groups = gr.groups || [];
          S.bots = [...new Set(S.groups.map(g => g.platform_id).filter(Boolean))];
          if (S.botId && !S.bots.includes(S.botId)) S.botId = S.bots[0] || '';
          if (!S.botId && S.bots.length) S.botId = S.bots[0];
          stillExists = S.groups.some(g => g.group_id === S.groupId);
          if (!stillExists) {
            const first = S.groups.find(g => g.platform_id === S.botId) || S.groups[0] || null;
            S.groupId = first ? first.group_id : '';
          }
        } catch (_) { stillExists = false; }
        if (!stillExists) {
          // 群记录已被删除：把影响明细与去向合并成一条 toast（不再被后续提示覆盖），然后回到总览
          toast(impact + '\n当前群记录已被删除，已返回总览');
          if (ctx && ctx.navigate) await ctx.navigate('overview');
          else if (ctx && ctx.renderPage) await ctx.renderPage();
          return;
        }
        toast(impact);
        if (ctx && ctx.renderPage) await ctx.renderPage(); else await loadInfo();
      } catch (err) { toast(err.message, true); }
    }, '清理中…');
  });

  await loadInfo();
  await loadGrpAdmins();
}

/* 最近一次清理的影响明细（每个表删了多少条），用于需要留在本页展示的场景 */
function purgeResultHtml(p) {
  const counts = p.counts || {};
  const rows = Object.entries(counts).filter(([, n]) => Number(n) > 0)
    .sort((a, b) => Number(b[1]) - Number(a[1]));
  return `<div class="panel" style="margin-top:10px;box-shadow:none">
      <h3>最近一次清理结果 ${scopeTag('group', '当前群')}</h3>
      <div class="rec-sum">${pill(`已删除 ${p.total} 条`, p.total ? 'warn' : 'ok', { icon: '⌫' })}<span class="muted small">group_id：${esc(p.gid)}</span></div>
      ${rows.length
        ? `<div class="tpl-var-chips">${rows.map(([k, n]) => `<span class="var-chip">${esc(k)} ${esc(n)}</span>`).join('')}</div>`
        : '<div class="muted small">（后端未返回明细）</div>'}
      <details class="mini-fold"><summary>清理明细 JSON（counts）</summary><div class="mini-fold-body">${jsonTree(counts, { title: 'group/purge counts', expand: 1 })}</div></details>
    </div>`;
}
