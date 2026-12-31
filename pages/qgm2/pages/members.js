/* pages/members.js —— 成员档案页（当前群作用域，仅当前群）。
 * 职责：成员同步 / 备注 / 标记退群 / 删除本地档案；没有任何跨群或全局操作。
 * 契约：export async function render(v, ctx)。
 */
import { apiGet, apiPost } from '../api.js';
import { $, esc, fmtTime, shortId, table, toast, uiPrompt, uiConfirm, noGroup, pill } from '../ui.js';
import { S } from '../state.js';
import { groupScopeText, scopeSection, scopeTag } from '../scope.js';

export async function render(v, ctx) {
  const gid = S.groupId;
  if (!gid) return noGroup(v, '成员档案', '仅当前群：成员事件与本地档案');
  const r = await apiGet('members', { group_id: gid, limit: 100 });
  const rows = r.members || [];
  const nActive = rows.filter(x => x.status === 'active').length;
  v.innerHTML = `<div class="page-title"><h2>成员档案</h2><p>仅当前群：来自群消息 / 成员事件的本地档案；不含 QQ 等级 / 账号年龄 / 共同群</p></div>
    ${scopeSection('group', '仅本群生效', `成员档案 · ${groupScopeText()}`, '同步 / 备注 / 标退群 / 删除都只作用于当前群，没有任何跨群或全局操作', `<div class="panel"><h3>成员列表 ${scopeTag('group', '仅当前群')}</h3><div class="row"><button class="btn" id="memSync" type="button">同步成员</button><button class="btn ghost" id="memReload" type="button">刷新列表</button><span class="muted small">同步 / 备注 / 标退群 / 删除都只作用于当前群</span></div>
      <div class="rec-sum">
        ${pill(`本次加载 ${rows.length} 人`, 'info', { icon: '◎' })}
        ${pill(`在群 ${nActive}`, nActive ? 'ok' : '')}
        ${pill(`已标记退群 ${rows.length - nActive}`, (rows.length - nActive) ? 'warn' : '')}
      </div>
      ${table([
        {label:'头像 / 昵称', html:r=>`${r.avatar ? `<img class="avatar" src="${esc(r.avatar)}" alt="">` : ''}<b>${esc(r.username || r.group_nickname || '未命名')}</b><br><span class="muted small mono wrap-any">${esc(r.openid || '-')}</span>`},
        {label:'身份', html:r=>{
          const role = String(r.role || 'member').toLowerCase();
          const map = { owner: ['群主', 'violet'], admin: ['群管理员', 'info'], member: ['普通成员', ''] };
          const info = map[role] || [r.role_label || role, ''];
          let tags = pill(r.role_label || info[0], info[1], { dot: false });
          // AstrBot 宿主管理员 / 本插件提醒管理员名单与 QQ 群身份是两套体系，同时展示
          if (r.is_astrbot_admin) tags += ' ' + pill('AstrBot 管理员', 'violet', { icon: '★', dot: false });
          if (r.is_plugin_admin) tags += ' ' + pill(r.plugin_admin_role === 'owner' ? '本群群主' : '本群管理员', r.plugin_admin_role === 'owner' ? 'violet' : 'info', { icon: '◆', dot: false });
          return tags;
        }},
        {label:'入 / 退群', html:r=>`<span class="cnt-badge" title="入群次数">+${esc(r.join_count ?? 0)}</span> <span class="cnt-badge" title="退群次数">-${esc(r.leave_count ?? 0)}</span>`},
        {label:'状态', html:r=>pill(r.status === 'active' ? '在群' : '已标记退群', r.status === 'active' ? 'ok' : 'warn')},
        {label:'最近出现', html:r=>`<span class="rec-time">${esc(fmtTime((r.last_seen || 0) * 1000))}</span>`},
        {label:'备注', html:r=>r.note ? `<span class="note-hint" title="${esc(r.note)}">${esc(r.note)}</span>` : '<span class="muted">-</span>'},
        {label:'操作', html:r=>`<div class="cell-actions"><button class="btn small ghost" data-mem="note" data-uid="${esc(r.openid)}" data-note="${esc(r.note || '')}">备注</button> <button class="btn small ghost" data-mem="refresh" data-uid="${esc(r.openid)}">刷新</button> <button class="btn small ghost" data-mem="left" data-uid="${esc(r.openid)}">标退群</button> <select data-mem-role="${esc(r.openid)}" aria-label="导入身份" style="width:auto;padding:2px 4px;font-size:11px"><option value="admin">管理员</option><option value="owner">群主</option></select> <button class="btn small ghost" data-mem="admin_import" data-uid="${esc(r.openid)}">导入身份</button> <button class="btn small danger" data-mem="delete" data-uid="${esc(r.openid)}">删除</button></div>`}
      ], rows, '暂无成员档案')}</div>`)}`;
  $('#memReload')?.addEventListener('click', () => render(v, ctx));
  v.querySelectorAll('[data-mem]').forEach(btn => btn.addEventListener('click', async () => {
    const uid = btn.dataset.uid, act = btn.dataset.mem;
    try {
      if (act === 'note') {
        const note = await uiPrompt('成员备注（留空清除）','' + (btn.dataset.note || ''),'成员备注'); if (note === null) return;
        await apiPost('members/update', { group_id: gid, openid: uid, note });
      } else if (act === 'refresh') {
        btn.disabled = true; await apiPost('member/refresh', { group_id: gid, openid: uid });
      } else if (act === 'left') {
        if (!await uiConfirm('确认把该成员标记为已退群？')) return;
        await apiPost('members/mark_left', { group_id: gid, openid: uid });
      } else if (act === 'admin_import') {
        const roleSel = btn.parentElement?.querySelector('[data-mem-role]');
        const role = roleSel ? roleSel.value : 'admin';
        await apiPost('admins/add', { group_id: gid, user_id: uid, role });
        toast(role === 'owner' ? '已按群主身份导入管理提醒名单' : '已按管理员身份导入管理提醒名单');
        await render(v, ctx); return;
      } else if (act === 'delete') {
        if (!await uiConfirm('确认删除该成员本地档案？此操作不可撤销。')) return;
        await apiPost('members/delete', { group_id: gid, openid: uid });
      }
      toast('成员操作已提交'); await render(v, ctx);
    } catch (e) { toast(e.message, true); btn.disabled = false; }
  }));
  $('#memSync')?.addEventListener('click', async () => {
    const btn = $('#memSync'); btn.disabled = true;
    try { const x = await apiPost('members/sync', { group_id: gid }); toast(`同步完成：${x.synced ?? x.count ?? 0} 人`); await render(v, ctx); }
    catch (e) { toast(e.message, true); btn.disabled = false; }
  });
}
