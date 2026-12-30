/* pages/lexicons.js —— 词库页（全局作用域）。
 * 职责：全局词库（所有群共用）——启停 / 重命名 / 导入导出 / 上游同步 / 命中测试。
 * 词库本身不属于任何群：列表请求不传 group_id；命中测试接口需要群上下文（lexicons/test 的
 * group_id 仅用于取该群生效关键词 + 群规），因此测试区块单独标注“借用当前上下文群评估，仅测试用”。
 * 契约：export async function render(v, ctx)。
 */
import { apiGet, apiPost, download } from '../api.js';
import { $, esc, table, toast, uiPrompt, uiConfirm, pill, jsonTree, stateBlock } from '../ui.js';
import { S } from '../state.js';
import { groupScopeText, scopeSection, scopeTag } from '../scope.js';

/* 词条数：只从真实字段推导（count 或 data 里的数组长度） */
function lexCount(r) {
  const d = r.data || {};
  const n = r.count ?? (Array.isArray(d.words) ? d.words.length : Array.isArray(d.entries) ? d.entries.length : Array.isArray(d.keywords) ? d.keywords.length : null);
  return n;
}

/* 命中测试结果摘要：只读取响应里真实存在的命中/结果字段，缺失就不显示 */
function lexTestSummary(r) {
  const src = (r && typeof r === 'object') ? r : { value: r };
  const arr = (v) => (Array.isArray(v) ? v.map(x => (x && typeof x === 'object') ? (x.word || x.keyword || x.rule || x.name || JSON.stringify(x)) : String(x)) : []);
  const hits = [...new Set([...arr(src.matched), ...arr(src.hits), ...arr(src.keywords), ...arr(src.matches)])];
  const resText = String(src.result ?? src.verdict ?? src.decision ?? '');
  const isHit = hits.length > 0 || /violation|违规|block|hit/i.test(resText);
  return `<div class="rec-sum">
      ${isHit ? pill('命中', 'err') : pill('未命中', 'ok')}
      ${resText ? pill('结果 ' + resText, isHit ? 'err' : 'ok') : ''}
      ${src.severity ? pill('严重度 ' + src.severity, 'warn') : ''}
      ${pill('命中项 ' + hits.length, hits.length ? 'err' : '')}
    </div>
    ${hits.length
      ? `<div class="tpl-var-chips">${hits.slice(0, 40).map(h => `<span class="var-chip">${esc(h)}</span>`).join('')}</div>`
      : '<div class="muted small">未命中任何词库关键词 / 群规</div>'}`;
}

export async function render(v, ctx) {
  const r = await apiGet('lexicons', {});
  const items = r.lexicons || r.items || [];
  const ctxGroup = S.groupId ? groupScopeText() : '';
  const nOn = items.filter(x => x.enabled).length;
  v.innerHTML = `<div class="page-title"><h2>词库</h2><p>全局词库（所有群共用）：启停 / 重命名 / 导入导出 / 上游同步 / 命中测试；不伪造自动学习</p></div>
    <div class="scope-note" data-tone="global">${scopeTag('global', '全局')}<span>这里的词库为<strong>全局共用</strong>：启用 / 停用、导入、删除会同时影响本插件下所有群，不属于某个群。</span></div>
    ${scopeSection('global', '全局', '全局词库', '内置 / 自定义 / 上游同步词库，所有群共用', `
      <div class="panel">
        <div class="row"><button class="btn" id="lexUp" type="button">检查上游更新</button>
          <label class="btn ghost" style="cursor:pointer">导入词库 JSON<input id="lexFile" type="file" accept=".json,application/json" style="display:none"></label>
          <span class="muted small">导入 / 上游同步会写入全局词库</span></div>
        <div class="rec-sum">
          ${pill(`词库 ${items.length} 个`, 'info', { icon: '✦' })}
          ${pill(`启用 ${nOn}`, nOn ? 'ok' : '')}
          ${pill(`停用 ${items.length - nOn}`, (items.length - nOn) ? 'warn' : '')}
        </div>
        ${table([
          {label:'名称', html:r=>`<b>${esc(r.name || '-')}</b>`},
          {label:'词条数', html:r=>{const n = lexCount(r); return n === null || n === undefined ? '<span class="muted">-</span>' : `<span class="cnt-badge">${esc(n)}</span>`;}},
          {label:'来源', html:r=>{const src = r.source || (r.data && r.data.source) || r.kind || '内置'; return pill(String(src), src === '内置' ? '' : 'info', { dot: false });}},
          {label:'启用', html:r=>pill(r.enabled ? '启用' : '停用', r.enabled ? 'ok' : 'warn')},
          {label:'操作', html:r=>`<div class="cell-actions"><button class="btn small ghost" data-lex-toggle="${esc(r.name)}" data-on="${r.enabled ? '1' : '0'}">${r.enabled ? '停用' : '启用'}</button> <button class="btn small ghost" data-lex-dl="${esc(r.name)}">导出</button> <button class="btn small ghost" data-lex-rename="${esc(r.name)}">重命名</button> <button class="btn small danger" data-lex-del="${esc(r.name)}">删除</button></div>`}
        ], items, '暂无词库')}
      </div>
      <div class="panel"><h3>命中测试 ${scopeTag('global', '仅测试')}</h3>
        <p class="muted small">词库是全局的；命中测试只借用<strong>当前上下文群${ctxGroup ? '「' + esc(ctxGroup) + '」' : '（未选择群，按空上下文）'}</strong>的生效关键词 + 群规做评估，仅用于测试，不写入任何数据。</p>
        <div class="row"><input id="lexTestText" placeholder="输入文本测试词库命中" aria-label="测试文本"><button class="btn ghost" id="lexTestBtn" type="button">测试命中</button></div><div id="lexTestOut" class="muted small">未测试</div></div>`)}`;
  $('#lexUp')?.addEventListener('click', async () => {
    try { const x = await apiPost('lexicons/upstream', {}); toast(x.updated ? `上游词库已更新 ${x.updated} 条` : '上游词库检查完成'); await render(v, ctx); }
    catch (e) { toast('上游同步不可用：' + e.message, true); }
  });
  $('#lexFile')?.addEventListener('change', async (e) => {
    const file = e.target.files && e.target.files[0]; if (!file) return;
    if (file.size > 3 * 1024 * 1024) return toast('词库文件超过 3MB 限制', true);
    try {
      const b64 = await new Promise((resolve, reject) => { const fr = new FileReader(); fr.onload = () => resolve(String(fr.result).split(',')[1] || ''); fr.onerror = () => reject(new Error('读取文件失败')); fr.readAsDataURL(file); });
      const x = await apiPost('lexicons/import', { filename: file.name, data_base64: b64 });
      toast(`导入完成：${x.imported ?? x.count ?? 0} 个词库`); await render(v, ctx);
    } catch (err) { toast(err.message, true); }
  });
  $('#lexTestBtn')?.addEventListener('click', async () => {
    const text = $('#lexTestText').value.trim(); if (!text) return toast('请输入测试文本', true);
    const out = $('#lexTestOut');
    out.className = '';
    out.innerHTML = stateBlock({ kind: 'empty', icon: '◌', title: '测试中…', desc: '正在调用 lexicons/test' });
    try {
      const x = await apiPost('lexicons/test', { group_id: S.groupId || '', text });
      out.innerHTML = `<div>${lexTestSummary(x)}</div><div style="margin-top:8px">${jsonTree(x, { title: 'POST lexicons/test 完整返回', expand: 1, maxStr: 110 })}</div>`;
    } catch (e) {
      out.innerHTML = stateBlock({ kind: 'error', icon: '⚠', title: '命中测试失败', desc: e.message || '请求失败' });
      toast(e.message, true);
    }
  });
  v.querySelectorAll('[data-lex-dl]').forEach(b => b.addEventListener('click', async () => {
    try { await download('lexicons/export', { name: b.dataset.lexDl }, b.dataset.lexDl + '.json'); }
    catch (e) { toast(e.message, true); }
  }));
  v.querySelectorAll('[data-lex-rename]').forEach(b => b.addEventListener('click', async () => {
    const old = b.dataset.lexRename;
    const nw = await uiPrompt('输入新的词库名称', old, '重命名词库'); if (!nw || !nw.trim() || nw.trim() === old) return;
    try { await apiPost('lexicons/rename', { old, new: nw.trim() }); toast('词库已重命名'); await render(v, ctx); }
    catch (e) { toast(e.message, true); }
  }));
  v.querySelectorAll('[data-lex-del]').forEach(b => b.addEventListener('click', async () => {
    const name = b.dataset.lexDel;
    if (!(await uiConfirm(`确认删除词库「${name}」？该词库的词条会一起删除且不可撤销。`, '删除词库', '确认删除', '取消'))) return;
    try { await apiPost('lexicons/delete', { name }); toast('词库已删除'); await render(v, ctx); }
    catch (e) { toast(e.message, true); }
  }));
  v.querySelectorAll('[data-lex-toggle]').forEach(b => b.addEventListener('click', async () => {
    try { await apiPost('lexicons/toggle', { name: b.dataset.lexToggle, enabled: b.dataset.on !== '1' }); toast('已更新'); await render(v, ctx); }
    catch (e) { toast(e.message, true); }
  }));
}
