/* pages/system.js —— 系统页（全局作用域）。
 * 职责：版本状态 / 全局设置（完整覆盖 /config/schema 的 57 项真实字段）/ 备份与维护 / 自检诊断；
 *   均对所有群生效，与机器人、群选择无关。
 * 说明：备份页（原 pages.backup）无导航入口，其「创建备份 / 恢复 / 删除 / 自检修复」能力已在本页，
 * 删除死代码后本页是唯一入口，索引与载荷保持不变。
 * 全局设置：字段、分组、类型、区间、默认值全部在运行时取自 GET /config/schema（_conf_schema.json），
 *   只渲染 /settings 真实返回的字段；保存统一走 POST /settings（引擎只提交修改过的字段）；复杂结构只读展示。
 * 契约：export async function render(v, ctx)。
 */
import { apiGet, apiPost, download } from '../api.js';
import { $, esc, fmtTime, table, toast, uiConfirm, pill, statCard, progressBar, copyBtn } from '../ui.js';
import { scopeSection, scopeTag } from '../scope.js';
import { GLOBAL_COMMON_KEYS, GLOBAL_GROUP_TITLES } from '../fieldsets.js';
import { renderSettingsForm } from '../settingsform.js';

/* 多行文本字段（值本身是长文本，改用 textarea 更好写） */
const TEXTAREA_KEYS = new Set(['common_ban', 'default_mute_reason', 'lexicon_upstream_url', 'lexicon_upstream_mirror']);

/* 从 schema 的 hint 里读出区间（如 “1-365”“30-604800，默认 6 小时”）；与默认值矛盾时不采用，避免误拦保存 */
function rangeFromHint(hint, def, type) {
  const m = /^\s*(\d+(?:\.\d+)?)\s*[-~]\s*(\d+(?:\.\d+)?)/.exec(String(hint || ''));
  if (!m) return {};
  const min = Number(m[1]), max = Number(m[2]);
  if (!(min <= max)) return {};
  const d = Number(def);
  if (Number.isFinite(d) && (d < min || d > max)) return {};
  return type === 'float' ? { min, max, step: 0.01 } : { min, max };
}

/* /config/schema（{ groups: {key: {description, hint, items}} }）→ 表单字段 + 分组 */
function schemaToForm(schema, settings, models, visionModels) {
  const realKeys = new Set(Object.keys(settings || {}));
  const groups = [], fields = [];
  let skipped = 0;
  for (const [gk, g] of Object.entries(schema && typeof schema === 'object' ? schema : {})) {
    const items = (g && typeof g === 'object' && g.items && typeof g.items === 'object') ? g.items : null;
    if (!items) continue;
    const gid = 'g_' + gk;
    const list = [];
    for (const [key, d] of Object.entries(items)) {
      if (!d || typeof d !== 'object') continue;
      if (!realKeys.has(key)) { skipped += 1; continue; }   // /settings 没返回的字段不渲染，避免伪造
      const rawType = String(d.type || 'string');
      const special = String(d._special || '');
      const label = String(d.description || key);
      const hint = String(d.hint || '');
      const base = { key, group: gid, label, hint, def: d.default };
      let f;
      if (rawType === 'bool') f = { ...base, type: 'bool' };
      else if (rawType === 'int') f = { ...base, type: 'int', ...rangeFromHint(hint, d.default, 'int') };
      else if (rawType === 'float') f = { ...base, type: 'float', ...rangeFromHint(hint, d.default, 'float') };
      else if (rawType === 'list' || rawType === 'str_list') f = { ...base, type: 'str_list', placeholder: '每行一条' };
      else if (Array.isArray(d.options) && d.options.length) f = { ...base, type: 'enum', options: d.options.map(String) };
      else if (rawType === 'string' || rawType === 'str') {
        if (special.startsWith('select_provider')) {
          const stt = special === 'select_provider_stt';
          const src = stt ? (visionModels || []) : (models || []);
          f = { ...base, type: 'select_provider', options: src.map(m => ({ value: String(m.id), label: String(m.label || m.id) })),
            emptyLabel: stt ? '（不自动转写）' : '（不指定 / 使用 AstrBot 当前默认）',
            hint: hint || (src.length ? '' : '未从 /providers 取到模型列表，仅可留空') };
        } else {
          f = { ...base, type: 'str', ...(TEXTAREA_KEYS.has(key) ? { maxlen: 8000 } : {}) };
        }
      } else f = { ...base, type: 'json' };   // dict / object 等复杂结构：只读展示
      fields.push(f); list.push(key);
    }
    if (list.length) groups.push({ id: gid, title: String(g.description || GLOBAL_GROUP_TITLES[gk] || gk), hint: String(g.hint || '') });
  }
  return { groups, fields, skipped };
}

export async function render(v, ctx) {
  const [st, settings, diag, prov, backups, cfg] = await Promise.all([
    apiGet('status'), apiGet('settings'), apiGet('diagnostics'),
    apiGet('providers').catch(() => ({ providers: [], vision_models: [] })),
    apiGet('backup/list').catch(() => ({ backups: [] })),
    apiGet('config/schema').catch(() => ({ schema: null }))
  ]);
  const s = settings.settings || {};
  const bkList = backups.backups || [];
  const chatModels = prov.providers || prov.chat || [];
  const sttModels = prov.stt_providers || prov.stt || prov.vision_models || [];
  const form = schemaToForm(cfg && cfg.schema, s, chatModels, sttModels);
  const fieldCount = form.fields.length;
  const scPassed = Number(st.selfcheck?.passed ?? 0), scTotal = Number(st.selfcheck?.total ?? 0);
  const checks = diag.checks || [];
  const bad = checks.filter(c => String(c.status || '').toLowerCase() !== 'ok');
  const checksGrid = checks.length
    ? `<div class="chk-grid">${checks.map(c => {
        const stt = String(c.status || '').toLowerCase();
        const cls = stt === 'ok' ? 'ok' : (stt === 'warn' ? 'warn' : 'err');
        const tone = stt === 'ok' ? 'ok' : (stt === 'warn' ? 'warn' : 'err');
        const ic = stt === 'ok' ? '✔' : (stt === 'warn' ? '!' : '⚠');
        return `<div class="chk-item ${cls}"><span class="chk-ic" aria-hidden="true">${ic}</span>`
          + `<span class="chk-txt"><span class="chk-t">${esc(c.title || '检查项')}</span>`
          + (c.detail ? `<span class="chk-d">${esc(c.detail)}</span>` : '')
          + (stt !== 'ok' && c.action ? `<span class="chk-d">建议：${esc(c.action)}</span>` : '')
          + `</span>${pill(stt === 'ok' ? '正常' : (stt === 'warn' ? '警告' : (c.status || '异常')), tone)}</div>`;
      }).join('')}</div>`
    : '<div class="empty">/diagnostics 未返回检查项</div>';
  v.innerHTML = `<div class="page-title"><h2>系统</h2><p>全局系统配置：全局设置 / 备份与维护 / 自检诊断（不区分机器人和群）</p></div>
    <div class="cards">
      ${statCard({ k: '版本', v: st.version || '-', sub: '插件版本', icon: '⎔' })}
      ${statCard({ k: 'Python', v: st.python || '-', sub: '运行环境', icon: '⌘' })}
      ${statCard({ k: '维护模式', v: st.maintenance ? '是' : '否', sub: st.maintenance ? '维护期间部分功能受限' : '未开启维护模式', icon: '⚙', tone: st.maintenance ? 'warn' : 'ok' })}
      ${statCard({ k: '自检通过', v: `${scPassed}/${scTotal}`, sub: bad.length ? `${bad.length} 项需处理` : '全部检查项正常', icon: '✔', tone: bad.length ? 'warn' : 'ok',
        bar: scTotal > 0 ? { value: scPassed, max: scTotal, display: `${scPassed} / ${scTotal}` } : null })}
    </div>
    ${scopeSection('global', '全局', '全局设置 · 备份与维护 · 自检诊断', '以下配置对所有群同时生效，与机器人和群选择无关',
      `${fieldCount ? `<div id="sysSetHost" class="set-host"></div>` : `<div class="panel"><h3>全局设置 ${scopeTag('global', '全局')}</h3><div class="empty">/config/schema 未返回可用字段（或接口不可用）：请检查插件 _conf_schema.json 与 /settings 是否正常</div></div>`}
    <div class="panel"><h3>备份与维护 ${scopeTag('global', '全局')}</h3>
      <div class="rec-sum">
        ${pill('自动备份：' + (s.auto_backup ? '已开启' : '未开启'), s.auto_backup ? 'ok' : 'warn')}
        ${pill(`保留 ${s.backup_retention_days ?? 7} 天`, 'info', { icon: '◷' })}
        ${pill(`现有备份 ${bkList.length} 个`, bkList.length ? 'info' : '', { icon: '▤' })}
      </div>
      <div class="row"><button class="btn" id="bkCreate" type="button">创建备份</button><button class="btn ghost" id="repairBtn" type="button">自检修复（自动备份）</button>
        ${st.version ? copyBtn(`QGM² ${st.version} · Python ${st.python || '-'}`, '复制版本信息', 'small ghost') : ''}</div>
      <p class="muted small">恢复 / 删除备份不可撤销，均需二次确认；自检修复前会自动创建备份。</p>
      ${table([
        {label:'文件', html:r=>`<span class="mono wrap-any">${esc(r.name || '-')}</span>`},
        {label:'来源', html:r=>pill(String(r.kind_label || r.kind || '-'), r.kind === 'manual' ? 'info' : '')},
        {label:'大小', html:r=>`<span class="cnt-badge">${((Number(r.size) || 0)/1024).toFixed(1)} KB</span>`},
        {label:'时间', html:r=>`<span class="rec-time">${esc(fmtTime((r.created_at || 0) * 1000))}</span>`},
        {label:'操作', html:r=>`<div class="cell-actions"><button class="btn small ghost" data-bk-act="export" data-name="${esc(r.name)}">下载</button> <button class="btn small ghost" data-bk-act="restore" data-name="${esc(r.name)}">恢复</button> <button class="btn small danger" data-bk-act="delete" data-name="${esc(r.name)}">删除</button></div>`}
      ], bkList, '暂无备份')}</div>
    <div class="panel"><h3>自检诊断 ${scopeTag('global', '全局')}</h3>
      <div class="rec-sum">${pill(`共 ${checks.length} 项`, 'info', { icon: '✔' })}${pill(`异常 ${bad.length}`, bad.length ? 'err' : 'ok')}</div>
      ${progressBar(scPassed, scTotal, { label: '自检通过进度', tone: bad.length ? 'warn' : 'ok', display: `${scPassed} / ${scTotal}` })}
      <div style="margin-top:10px">${checksGrid}</div>
    </div>`)}`;
  $('#bkCreate')?.addEventListener('click', async () => {
    try { await apiPost('backup/create', {}); toast('备份已创建'); await render(v, ctx); } catch (e) { toast(e.message, true); }
  });
  $('#repairBtn')?.addEventListener('click', async () => {
    if (!await uiConfirm('执行数据自检修复？修复前会自动创建备份。')) return;
    try {
      const x = await apiPost('maintenance/repair', { confirm: true });
      const acts = (x.repair && Array.isArray(x.repair.actions)) ? x.repair.actions : [];
      const okN = acts.filter(a => a.ok).length, failN = acts.length - okN;
      const rem = Array.isArray(x.remaining_bad) ? x.remaining_bad : [];
      if (failN > 0) {
        const badActs = acts.filter(a => !a.ok).map(a => `${a.name}：${a.detail || '失败'}`).join('；');
        toast(`修复部分失败（失败 ${failN} 项）：${badActs}`, true);
      } else if (rem.length > 0) {
        const names = rem.slice(0, 4).map(c => c.title || c.code).join('、');
        toast(`自动修复完成 ${okN} 项，仍有 ${rem.length} 项需手动处理：${names}${rem.length > 4 ? ' 等' : ''}`);
      } else {
        toast(`修复完成：${okN} 项操作成功，自检全部通过`);
      }
      await render(v, ctx);
    } catch (e) { toast(e.message, true); }
  });
  v.querySelectorAll('[data-bk-act]').forEach(b => b.addEventListener('click', async () => {
    const name = b.dataset.name, act = b.dataset.bkAct;
    try {
      if (act === 'export') { await download('backup/export', { name }, name); return; }
      if (!await uiConfirm(act === 'restore' ? `恢复备份 ${name}？当前数据会先自动保护备份。` : `删除备份 ${name}？`)) return;
      await apiPost(act === 'restore' ? 'backup/restore' : 'backup/delete', { name, confirm: true });
      toast(act === 'restore' ? '恢复完成，请重新加载页面' : '已删除'); await render(v, ctx);
    } catch (e) { toast(e.message, true); }
  }));
  if (!fieldCount) return;
  renderSettingsForm($('#sysSetHost'), {
    mode: 'global', scopeKey: 'global',
    groups: form.groups, fields: form.fields,
    values: s, saveLabel: '保存全局设置',
    commonKeys: GLOBAL_COMMON_KEYS,   // 「只看常用项」= 原 14 项常用设置
    note: `字段全部来自 /config/schema（${fieldCount} 项${form.skipped ? `，另有 ${form.skipped} 项 /settings 未返回已跳过` : ''}），只提交修改过的字段`,
    onSave: async (payload) => {
      await apiPost('settings', payload);
      toast('全局设置已保存');
      await render(v, ctx);
    },
  });
}
