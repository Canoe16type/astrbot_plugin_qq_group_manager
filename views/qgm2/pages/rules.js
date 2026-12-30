/* pages/rules.js —— 群规页（当前群作用域，仅当前群）。
 * 职责：当前群规的增删改 / 套用内置模板；跨群复制与清空属于危险/跨群操作，
 * 单独收进页尾「跨群与危险操作」区块并标红，执行前一律二次确认。
 * 契约：export async function render(v, ctx)。
 */
import { apiGet, apiPost } from '../api.js';
import { $, esc, shortId, table, toast, uiConfirm, noGroup, pill, severityPill } from '../ui.js';
import { S } from '../state.js';
import { groupScopeText, scopeSection, scopeTag } from '../scope.js';

export async function render(v, ctx) {
  const gid = S.groupId;
  if (!gid) return noGroup(v, '群规', '仅当前群：群规增删改与套用模板');
  const [r, tpl] = await Promise.all([apiGet('rules', { group_id: gid }), apiGet('rules/templates')]);
  const rows = r.rules || [];
  const nOn = rows.filter(x => x.enabled).length;
  v.innerHTML = `<div class="page-title"><h2>群规</h2><p>仅当前群：群规增删改与套用内置模板（只包含插件实际字段：内容 / 严重度 / 禁言分钟 / 启用状态）</p></div>
    ${scopeSection('group', '仅本群生效', `当前群规 · ${groupScopeText()}`, '保存 / 启用 / 删除都只影响当前群', `
      <div class="panel"><h3>当前群规 ${scopeTag('group', '仅本群生效')}</h3>
      <div class="rec-sum">
        ${pill(`共 ${rows.length} 条`, 'info', { icon: '▤' })}
        ${pill(`启用 ${nOn}`, nOn ? 'ok' : '')}
        ${pill(`停用 ${rows.length - nOn}`, (rows.length - nOn) ? 'warn' : '')}
      </div>
      ${table([
        {label:'内容', html:r=>`<span class="wrap-any" title="${esc(r.content || r.name || '')}">${esc(r.content || r.name || '-')}</span>`},
        {label:'严重度', html:r=>severityPill(r.severity || 'normal')},
        {label:'禁言分钟', html:r=>`<span class="cnt-badge" title="命中后禁言分钟数">${esc(r.mute_minutes ?? 0)} 分</span>`},
        {label:'启用', html:r=>pill(r.enabled ? '启用' : '停用', r.enabled ? 'ok' : 'warn')},
        {label:'操作', html:r=>`<div class="cell-actions"><button class="btn small ghost" data-rule-toggle="${esc(r.id)}" data-on="${r.enabled ? '1' : '0'}">${r.enabled ? '停用' : '启用'}</button> <button class="btn small danger" data-del-rule="${esc(r.id)}">删除</button></div>`}
      ], rows, '暂无群规')}
      <div class="row"><input id="ruleContent" placeholder="新增群规内容" aria-label="新增群规内容"><select id="ruleSev" aria-label="严重度"><option value="normal">normal（普通）</option><option value="high">high（高）</option><option value="low">low（低）</option></select><input id="ruleMin" type="number" min="0" value="10" style="width:88px" aria-label="禁言分钟" title="禁言分钟"><button class="btn" id="ruleAdd" type="button">添加</button></div></div>
      <div class="panel"><h3>套用内置模板 ${scopeTag('group', '仅本群生效')}</h3><div class="row">${(tpl.templates || []).map(t => `<button class="btn ghost small" data-tpl="${esc(t.name)}" title="${esc(t.desc || '')}">${esc(t.name)}</button>`).join('') || '<span class="muted">无模板</span>'}</div>
      <p class="muted small">套用后写入当前群群规，不影响其他群。</p></div>`)}
    ${scopeSection('danger', '跨群 / 危险操作', '跨群复制与清空', '都会影响其他群或不可撤销，执行前有二次确认并写审计日志', `<div class="grid2">
      <div class="panel"><h3>复制群规到其他群 ${scopeTag('danger', '跨群')}</h3>
        <div class="row"><select id="ruleTarget">${S.groups.filter(x => x.group_id !== gid).map(x => `<option value="${esc(x.group_id)}">${esc(x.alias || x.remote_name || shortId(x.raw_group_id || x.group_id))}</option>`).join('') || '<option value="">暂无其他群</option>'}</select>
        <select id="ruleMode"><option value="append">追加（跳过重复）</option><option value="replace">覆盖目标群原有群规</option></select>
        <button class="btn small" id="ruleTransfer" type="button">复制过去</button></div>
        <p class="muted small">只复制当前群已保存的群规，目标群最多选一个；覆盖模式会先清空目标群群规。</p></div>
      <div class="panel"><h3>清空本群群规 ${scopeTag('danger', '不可撤销')}</h3><p class="muted small">危险操作，需要二次确认，执行后会写入审计日志。</p><div class="row"><button class="btn danger small" id="ruleClear" type="button">清空当前群规</button></div></div>
    </div>`)}`;
  $('#ruleTransfer')?.addEventListener('click', async () => {
    const target = $('#ruleTarget')?.value; if (!target) return toast('没有可复制的目标群', true);
    const mode = $('#ruleMode').value;
    if (mode === 'replace' && !(await uiConfirm('覆盖模式会先清空目标群原有群规，确定继续吗？', '复制群规', '覆盖并复制', '取消'))) return;
    try { const x = await apiPost('rules/transfer', { group_id: gid, target_group_ids: [target], mode }); toast(`已复制 ${x.copied?.[target] ?? x.count ?? 0} 条群规`); }
    catch (e) { toast(e.message, true); }
  });
  $('#ruleClear')?.addEventListener('click', async () => {
    if (!(await uiConfirm('确认清空当前群的全部群规？此操作不可撤销。', '清空群规', '确认清空', '取消'))) return;
    try { const x = await apiPost('rules/clear', { group_id: gid, confirm: true }); toast(`已清空 ${x.cleared ?? 0} 条群规`); await render(v, ctx); }
    catch (e) { toast(e.message, true); }
  });
  v.querySelectorAll('[data-rule-toggle]').forEach(b => b.addEventListener('click', async () => {
    try { await apiPost('rules/update', { group_id: gid, id: Number(b.dataset.ruleToggle), enabled: b.dataset.on !== '1' }); toast('群规已更新'); await render(v, ctx); }
    catch (e) { toast(e.message, true); }
  }));
  v.querySelectorAll('[data-del-rule]').forEach(b => b.addEventListener('click', async () => {
    if (!await uiConfirm('确认删除该群规？')) return;
    try { await apiPost('rules/delete', { group_id: gid, id: Number(b.dataset.delRule) }); toast('已删除'); await render(v, ctx); } catch (e) { toast(e.message, true); }
  }));
  $('#ruleAdd')?.addEventListener('click', async () => {
    const content = $('#ruleContent').value.trim(); if (!content) return toast('请输入群规内容', true);
    try { await apiPost('rules', { group_id: gid, content, severity: $('#ruleSev').value, mute_minutes: Number($('#ruleMin').value) || 0, enabled: true }); toast('已添加'); await render(v, ctx); }
    catch (e) { toast(e.message, true); }
  });
  v.querySelectorAll('[data-tpl]').forEach(b => b.addEventListener('click', async () => {
    if (!await uiConfirm(`套用模板「${b.dataset.tpl}」？`)) return;
    try { await apiPost('rules/apply_template', { group_id: gid, name: b.dataset.tpl }); toast('已套用'); await render(v, ctx); } catch (e) { toast(e.message, true); }
  }));
}
