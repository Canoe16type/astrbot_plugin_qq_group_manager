/* pages/groupsettings.js —— 群设置页（当前群作用域，页内唯一作用域）。
 * 职责：把 qgm2/core/settings.py 的 GROUP_SCHEMA / GROUP_DEFAULTS 全部 51 项真实字段按类别分组展示与编辑。
 * 数据：GET /group/settings（返回 GROUP_DEFAULTS + 本群已存覆盖，带 stored_count）；保存 POST /group/settings（只提交修改过的字段）。
 * 复用：字段目录来自 ../fieldsets.js，表单引擎来自 ../settingsform.js（与系统页全局设置同一套交互与校验）。
 * 契约：export async function render(v, ctx)。
 */
import { apiGet, apiPost } from '../api.js';
import { $, esc, toast, uiConfirm, noGroup, pill, progressBar } from '../ui.js';
import { S } from '../state.js';
import { groupScopeText, scopeSection, scopeTag } from '../scope.js';
import { GROUP_FIELDS, GROUP_GROUPS } from '../fieldsets.js';
import { renderSettingsForm } from '../settingsform.js';

export async function render(v, ctx) {
  const gid = S.groupId;
  if (!gid) return noGroup(v, '群设置', '本群生效：审核 / 关键词 / 举报 / 成员 / 证据 / 入群审批 / 申诉 全部群设置');
  const [gs, lx] = await Promise.all([
    apiGet('group/settings', { group_id: gid }),
    apiGet('lexicons').catch(() => ({ lexicons: [] }))
  ]);
  const values = gs.settings || gs.group_settings || {};
  const storedCount = Number(gs.stored_count || 0);
  const totalFields = GROUP_FIELDS.length;
  v.innerHTML = `<div class="page-title"><h2>群设置</h2><p>当前群完整设置：${totalFields} 项真实字段，按类别分组，可搜索 / 校验 / 恢复默认；只写入当前群</p></div>
    ${scopeSection('group', '当前群', `群设置 · ${groupScopeText()}`,
      '只作用于当前群，随顶部「当前群」切换；保存调用 POST /group/settings，仅提交修改过的字段',
      `<div class="panel"><h3>本群覆盖情况 ${scopeTag('group', '当前群')}</h3>
        <div class="rec-sum">
          ${pill(`本群显式覆盖 ${storedCount} 项`, storedCount ? 'ok' : 'info', { icon: '◈' })}
          ${pill(`字段总数 ${totalFields}`, 'info', { icon: '≡' })}
          ${pill(`继承默认 ${Math.max(0, totalFields - storedCount)} 项`, '')}
          <span class="muted small">未覆盖的字段使用 GROUP_DEFAULTS 默认值；“恢复默认值”只改表单，点保存才写入后端。</span>
        </div>
        ${progressBar(storedCount, totalFields, { label: '本群覆盖比例（stored_count / 字段总数）', tone: 'info', display: `${storedCount} / ${totalFields}` })}
        <div class="row" style="margin:10px 0 0"><button class="btn ghost small" id="grpResetInherit" type="button" ${storedCount ? '' : 'disabled'}>清除本群覆盖（恢复继承默认值）</button></div>
      </div>
      <div id="grpSetHost" class="set-host"></div>`)}`;
  $('#grpResetInherit')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    if (btn.disabled) return;
    if (!await uiConfirm('清除本群已保存的全部覆盖项，回到默认值？此操作不可撤销。', '清除本群覆盖', '清除覆盖')) return;
    btn.disabled = true; btn.textContent = '处理中…';
    try { await apiPost('group/settings/reset', { group_id: gid, confirm: true }); toast('已清除本群覆盖'); await render(v, ctx); }
    catch (err) { toast(err.message, true); btn.disabled = false; btn.textContent = '清除本群覆盖（恢复继承默认值）'; }
  });
  renderSettingsForm($('#grpSetHost'), {
    mode: 'group', scopeKey: 'group:' + gid,
    groups: GROUP_GROUPS, fields: GROUP_FIELDS,
    values, lexicons: (lx.lexicons || lx.items || []), saveLabel: '保存本群设置',
    note: '字段与 GROUP_SCHEMA 一一对应，仅提交修改过的字段',
    onSave: async (payload) => {
      await apiPost('group/settings', { group_id: gid, settings: payload });
      toast('本群设置已保存');
      await render(v, ctx);
    },
  });
}
