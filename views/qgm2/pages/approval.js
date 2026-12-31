/* pages/approval.js —— 入群审批页（当前群作用域，单一作用域）。
 * 职责：本群「待处理入群申请」+「本群管理员提醒名单」。
 * 说明：QQ 自动审批策略/白名单已独立为「自动审批」页（pages/autoapproval.js，platform_id 作用域），
 * 本页不再渲染、也不再请求 auto-approval/list；两页职责不重叠。
 * 视觉：申请人卡片（头像首字母 + 验证消息引用框 + 状态胶囊 + 主/危险操作），管理员名单改为胶囊 + 删除按钮。
 * 契约：export async function render(v, ctx)。
 */
import { apiGet, apiPost } from '../api.js';
import {
  $, esc, fmtTime, shortId, toast, uiConfirm, pill, emptyState, copyBtn, withPending,
} from '../ui.js';
import { S } from '../state.js';
import { groupScopeText, scopeSection, scopeTag } from '../scope.js';

/* 申请人卡片：验证消息用引用框呈现（长文本可滚动），状态用语义胶囊 */
function requestCardHtml(r) {
  const name = r.username || r.nickname || '未提供昵称';
  const uid = String(r.member_openid || r.openid || r.user_id || '');
  const initial = String(name).trim().slice(0, 1).toUpperCase() || '?';
  const verify = String(r.verify_info || r.risk_tips || '').trim();
  const rawStatus = String(r.status || '').toLowerCase();
  const stPill = rawStatus
    ? pill(r.status, (rawStatus === 'pending' ? 'warn' : (rawStatus === 'approved' || rawStatus === 'accepted' ? 'ok' : '')))
    : pill('待处理', 'warn');
  return `<article class="req-card">
      <div class="req-av" aria-hidden="true">${esc(initial)}</div>
      <div class="req-main">
        <div class="req-name"><b>${esc(name)}</b>${stPill}</div>
        <div class="req-id">${esc(r.username || r.nickname || '未提供昵称')}${uid ? ` · ${esc(uid)}` : ''}</div>
        <blockquote class="quote"><span class="quote-k">验证消息</span>${verify ? esc(verify) : '<span class="muted small">（未填写验证信息）</span>'}</blockquote>
        <div class="mod-tags">
          ${pill('申请时间 ' + fmtTime(r.apply_at || r.created_at || r.ts), 'info', { icon: '◷' })}
          ${r.join_request_id ? pill('join_request_id ' + shortId(r.join_request_id), 'violet', { icon: '#' }) : ''}
          ${r.risk_tips && r.verify_info ? pill('风险提示：' + r.risk_tips, 'warn') : ''}
        </div>
      </div>
      <div class="req-actions">
        <button class="btn small" type="button" data-ap="approve" data-uid="${esc(uid)}">通过</button>
        <button class="btn small danger" type="button" data-ap="reject" data-uid="${esc(uid)}">拒绝</button>
        ${uid ? copyBtn(uid, '复制 openid', 'small ghost', '复制申请人 openid') : ''}
      </div>
    </article>`;
}

export async function render(v, ctx) {
  const gid = S.groupId;
  const [req, adm] = await Promise.all([
    gid ? apiGet('approval/requests', { group_id: gid }) : Promise.resolve({ requests: [] }),
    gid ? apiGet('admins', { group_id: gid }).catch(() => ({ admins: [] })) : Promise.resolve({ admins: [] })
  ]);
  const rows = req.requests || req.list || [];
  const admins = adm.admins || [];
  const groupBody = gid ? `
      <div class="panel"><h3>待处理申请 ${scopeTag('group', '当前群')}</h3>
        <div class="rec-sum">
          ${pill(`待处理 ${rows.length} 条`, rows.length ? 'warn' : 'ok', { icon: '⌁' })}
          <span class="muted small">通过 / 拒绝都会携带 join_request_id；缺失时由后端向 QQ 补查</span>
        </div>
        ${rows.length
          ? `<div class="req-list">${rows.map(requestCardHtml).join('')}</div>`
          : emptyState('暂无待审批申请', '有新的入群申请时，会按本群审批设置提醒管理员', '', '⌁')}
      </div>
      <div class="panel"><h3>本群管理员提醒名单 ${scopeTag('group', '当前群')}</h3>
        <div class="row">
          <input id="adminUid" placeholder="管理员 openid" style="flex:1;min-width:180px" aria-label="管理员 openid">
          <select id="adminRole" aria-label="管理员身份"><option value="admin">admin</option><option value="owner">owner</option></select>
          <button class="btn small" id="adminAdd" type="button">添加</button>
        </div>
        <div id="adminList" class="admin-chips muted small">加载中…</div>
        <p class="muted small">名单只对当前群生效，入群申请提醒会发给名单内的管理员。</p></div>`
    : `<div class="panel">${emptyState('请先在上方选择当前群', '本页只展示当前群的待审批申请', '', '◎')}</div>`;
  v.innerHTML = `<div class="page-title"><h2>入群审批</h2><p>仅本群待审批申请与本群管理员提醒名单；自动审批策略与白名单请到「自动审批」页（当前机器人作用域）</p></div>
    ${scopeSection('group', '当前群', `入群审批 · ${gid ? groupScopeText() : '未选择群'}`,
      '待处理申请与管理员提醒名单只作用于当前群，随顶部「当前群」切换', groupBody)}`;
  if (!gid) return;
  const al = $('#adminList');
  if (al) {
    al.innerHTML = admins.length
      ? admins.map(a => {
          const role = String(a.role || 'admin');
          return `<span class="admin-chip">${pill(role === 'owner' ? '群主' : (role === 'admin' ? '管理员' : role), role === 'owner' ? 'violet' : 'info')}`
            + `<span class="ac-id wrap-any" title="${esc(a.user_id)}">${esc(a.user_id || '-')}</span>`
            + (role === 'owner' ? '<span class="muted small">默认 · 来自群信息</span>' : `<button class="btn small danger" type="button" data-admin-rm="${esc(a.user_id)}" aria-label="移除管理员 ${esc(a.user_id)}">×</button>`)
            + '</span>';
        }).join('')
      : '暂无管理员提醒名单';
  }
  al?.querySelectorAll('[data-admin-rm]').forEach(b => b.addEventListener('click', async () => {
    try { await apiPost('admins/remove', { group_id: gid, user_id: b.dataset.adminRm }); toast('已移除'); await render(v, ctx); } catch (e) { toast(e.message, true); }
  }));
  $('#adminAdd')?.addEventListener('click', async () => {
    const uid = $('#adminUid').value.trim(); if (!uid) return toast('请输入管理员 openid', true);
    try { await apiPost('admins/add', { group_id: gid, user_id: uid, role: $('#adminRole').value }); toast('已添加'); await render(v, ctx); } catch (e) { toast(e.message, true); }
  });
  v.querySelectorAll('[data-ap]').forEach(btn => btn.addEventListener('click', async () => {
    const action = btn.dataset.ap, uid = btn.dataset.uid;
    if (!await uiConfirm(`确认${action === 'approve' ? '通过' : '拒绝'}该入群申请？`)) return;
    await withPending(btn, async () => {
      try { await apiPost('approval/action', { group_id: gid, member_openid: uid, action }); toast('审批已提交'); await render(v, ctx); }
      catch (e) { toast(e.message, true); }
    }, '提交中…');
  }));
}
