/* pages/evidence.js —— 证据库页（当前群作用域）。
 * 职责：当前群的图片证据列表（缩略图 + 元信息）、证据存储统计与过期证据清理。
 * 使用的真实接口（字段来自 qgm2/interfaces/astrbot/web_handlers.py 与 moderation_repository，不猜字段）：
 *  - GET evidence/list?group_id&limit → 响应键为 evidence（不是 items）：
 *      {id, group_id, verdict_id, rel_path, mime, size, created_at, data_url?}
 *      后端硬限制：只有前 4 条且 size<=512KB 的条目才附带 data_url 缩略图，其余条目只给元信息（页面显示占位，不伪造图片）。
 *  - GET evidence/stats?group_id → {stats:{files,count,total_bytes,bytes}}；后端不按群过滤，是全库合计（页面已明确标注）。
 *  - POST evidence/cleanup {confirm:true} → {removed, stats}；后端按 keep_days 清理全库（不区分群）过期证据文件与记录。
 *  - 后端没有单条删除接口：页面不提供单条删除，也不伪造该能力。
 * 视觉：图片网格卡（尺寸 / mime / 大小 / 关联判定徽标）+ 存储统计卡 + 真实比例进度卡（可预览比例、本次加载占全库体积）。
 * 约定：清理走 uiConfirm 二次确认 + 按钮 pending 防重复 + 成功 toast 并刷新列表与统计；
 *      加载态 / 空态 / 错误重试都在本页内闭环；页面不反向 import app.js。
 * 契约：export async function render(v, ctx)。
 */
import { apiGet, apiPost } from '../api.js';
import {
  $, esc, fmtTime, pill, loadingBlock, errorBlock, withPending, fmtBytes, toast, uiConfirm, noGroup,
  progressBar, chipBar, emptyState, copyBtn, statCard,
} from '../ui.js';
import { S, EVD_STATE } from '../state.js';
import { groupScopeText, scopeSection, scopeTag } from '../scope.js';

/* 页面内状态：缩略图筛选（纯前端筛选已加载的真实条目，不改变请求与载荷） */
const EVD_VIEW = { filter: 'all' };
/* 最近一次加载到的条目与统计：用于统计区的真实比例进度卡（不重新请求） */
const EVD_LAST = { rows: [], stats: null };

const EVD_FILTERS = [
  { id: 'all', label: '全部' },
  { id: 'thumb', label: '可预览缩略图' },
  { id: 'plain', label: '未内联预览' },
];

/* 证据卡片网格：有 data_url 直接显示缩略图，否则显示占位并说明后端规则 */
function evidenceGridHtml(rows, filter = 'all') {
  const all = rows || [];
  if (!all.length) {
    return emptyState('当前群暂无图片证据', '举报 / 违规消息带图时，后端才会保存证据文件', '', '▣');
  }
  const list = filter === 'thumb' ? all.filter(r => r.data_url)
    : (filter === 'plain' ? all.filter(r => !r.data_url) : all);
  if (!list.length) {
    return stateBlockEmpty(filter === 'thumb' ? '本次加载的条目里没有可内联预览的缩略图' : '本次加载的条目都带了缩略图');
  }
  return `<div class="evd-grid">${list.map((r, i) => {
    const thumb = r.data_url
      ? `<img class="evd-thumb" src="${esc(r.data_url)}" alt="证据 #${esc(r.id)} 缩略图" loading="lazy">`
      : `<div class="evd-thumb evd-thumb-ph" title="后端只对前 4 条且 ≤512KB 的证据返回 data_url 缩略图">
           <span>未内联预览</span>
           <span class="muted small">第 ${i + 1} 条 · ${esc(r.mime || '未知类型')}</span>
         </div>`;
    return `<div class="evd-card">
        ${thumb}
        <div class="evd-meta">
          <div class="evd-line"><b>证据 #${esc(r.id)}</b>${pill(r.mime || '未知类型', 'info')}</div>
          <div class="evd-line">
            ${r.verdict_id ? pill('关联判定 #' + r.verdict_id, 'violet', { icon: '⚖' }) : '<span class="muted small">无关联判定</span>'}
          </div>
          <div class="evd-line muted small">${esc(fmtBytes(r.size))}${r.size != null ? ` · ${esc(r.size)} 字节` : ''} · ${esc(fmtTime((r.created_at || 0) * 1000))}</div>
          <div class="evd-line mono small wrap-any" title="${esc(r.rel_path || '')}">${esc(r.rel_path || '-')}</div>
          <div class="evd-line">${copyBtn(String(r.rel_path || ''), '复制路径', 'small ghost', '复制证据相对路径')}</div>
        </div>
      </div>`;
  }).join('')}</div>`;
}
/* 空筛选提示（复用统一空态组件） */
function stateBlockEmpty(title) {
  return emptyState(title, '可切换上方筛选查看其他证据', '', '◌');
}

/* 统计卡片：前三项来自 evidence/stats（全库合计），最后一项来自后端缩略图内联规则 */
function statsCardsHtml(s) {
  const files = s.files ?? s.count ?? 0;
  const bytes = s.total_bytes ?? s.bytes ?? 0;
  return statCard({ k: '全库证据文件', v: files, sub: '全部群合计', icon: '▣' })
    + statCard({ k: '全库占用体积', v: fmtBytes(bytes), sub: `${bytes} 字节`, icon: '◍' })
    + statCard({ k: '本群列表条数', v: EVD_STATE.loaded ?? 0, sub: '本次加载到的证据条数', icon: '≡', id: 'evdLoadedCount' })
    + statCard({ k: '缩略图内联', v: '≤4', sub: '前 4 条且 ≤512KB（后端限制）', icon: '◫' });
}

/* 真实比例进度卡：① 本次加载条目里带缩略图的比例；② 本次加载证据体积占全库体积的比例 */
function ratioCardsHtml() {
  const rows = EVD_LAST.rows || [];
  const st = EVD_LAST.stats;
  const nThumb = rows.filter(r => r.data_url).length;
  const loadedBytes = rows.reduce((n, r) => n + (Number(r.size) || 0), 0);
  const totalBytes = st ? Number(st.total_bytes ?? st.bytes ?? 0) : 0;
  const a = rows.length
    ? progressBar(nThumb, rows.length, { label: '本次加载中带缩略图', tone: 'info', display: `${nThumb} / ${rows.length} 条` })
    : '<div class="muted small">尚未加载到本群证据条目</div>';
  const b = (st && totalBytes > 0)
    ? progressBar(Math.min(loadedBytes, totalBytes), totalBytes, { label: '本次加载证据体积 / 全库体积', tone: 'violet', display: `${fmtBytes(loadedBytes)} / ${fmtBytes(totalBytes)}` })
    : '<div class="muted small">全库体积不可用（evidence/stats 未返回 total_bytes）</div>';
  return `<div class="aa-stats">
      ${rows.length ? `<div class="aa-stat"><span class="aa-k">本次加载条目</span><span class="aa-v">${rows.length}</span>${pill(`带缩略图 ${nThumb}`, nThumb ? 'ok' : '')}</div>` : ''}
      ${st && Number(st.files ?? st.count ?? 0) > 0 ? `<div class="aa-stat"><span class="aa-k">全库文件数</span><span class="aa-v">${esc(st.files ?? st.count ?? 0)}</span>${pill('全库合计', 'info')}</div>` : ''}
    </div>
    <div style="margin-top:10px;display:flex;flex-direction:column;gap:8px">${a}${b}</div>`;
}

/* 同步「本群列表条数」卡片与比例卡：列表 / 统计加载完成后调用 */
function syncLoadedCard() {
  const el = $('#evdLoadedCount');
  if (el) el.textContent = String(EVD_STATE.loaded ?? 0);
  const box = $('#evdRatio');
  if (box) box.innerHTML = ratioCardsHtml();
}

/* 加载证据列表（GET evidence/list）：失败时在列表区给出重试按钮 */
async function loadList(gid) {
  const box = $('#evdList');
  if (!box) return;
  box.innerHTML = loadingBlock('证据列表加载中…');
  try {
    const r = await apiGet('evidence/list', { group_id: gid, limit: EVD_STATE.limit });
    // 真实响应键是 evidence；items 兜底仅防旧版本字段名，不改变行为
    const rows = r.evidence || r.items || [];
    EVD_STATE.loaded = rows.length;
    EVD_LAST.rows = rows;
    box.innerHTML = `<div class="rec-sum">
        ${pill(`本次加载 ${rows.length} 条`, 'info', { icon: '▣' })}
        ${pill(`带缩略图 ${rows.filter(x => x.data_url).length}`, rows.some(x => x.data_url) ? 'ok' : '')}
      </div>${evidenceGridHtml(rows, EVD_VIEW.filter)}`;
    syncLoadedCard();
  } catch (e) {
    box.innerHTML = errorBlock('证据列表加载失败：' + (e.message || '请求失败'), 'data-evd-retry="list"');
  }
}

/* 加载证据统计（GET evidence/stats，全库口径）：失败时在统计区给出重试按钮 */
async function loadStats() {
  const box = $('#evdStats');
  if (!box) return;
  box.innerHTML = `<div class="card"><div class="k">加载中…</div><div class="v" style="font-size:18px">…</div><div class="s">evidence/stats</div></div>`;
  try {
    const r = await apiGet('evidence/stats', { group_id: S.groupId });
    EVD_LAST.stats = r.stats || {};
    box.innerHTML = statsCardsHtml(r.stats || {});
    syncLoadedCard();
  } catch (e) {
    EVD_LAST.stats = null;
    box.innerHTML = `<div style="grid-column:1/-1">${errorBlock('证据统计加载失败：' + (e.message || '请求失败'), 'data-evd-retry="stats"')}</div>`;
  }
}

export async function render(v, ctx) {
  const gid = S.groupId;
  if (!gid) return noGroup(v, '证据库', '仅当前群：图片证据列表、存储统计与过期清理');
  // 切换群时回到默认显示条数，避免沿用上一个群的 limit
  if (EVD_STATE.groupId !== gid) { EVD_STATE.groupId = gid; EVD_STATE.limit = 50; EVD_STATE.loaded = 0; EVD_VIEW.filter = 'all'; EVD_LAST.rows = []; EVD_LAST.stats = null; }
  const scopeText = groupScopeText();
  v.innerHTML = `<div class="page-title"><h2>证据库</h2><p>仅当前群：图片证据列表（前 4 张 ≤512KB 显示缩略图，其余只显示元信息）、全库统计与过期清理</p></div>
    ${scopeSection('group', '仅本群生效', `证据库 · ${scopeText}`,
      '证据列表按当前群过滤，随顶部「当前群」切换；统计与清理为后端全库行为，已在卡片与按钮说明中标注', `
      <div class="panel">
        <h3>本群图片证据 ${scopeTag('group', '仅当前群')}</h3>
        <div class="row rec-toolbar">
          <div class="filter-row" id="evdChips">
            <span class="filter-k">显示</span>
            ${chipBar(EVD_FILTERS, EVD_VIEW.filter, 'data-evd-filter', { ariaLabel: '按缩略图可预览性筛选' })}
          </div>
          <label class="scope-box" title="后端无分页参数：按 limit 取最近 N 条">显示条数
            <select id="evdLimit">${[20, 50, 100, 200].map(n => `<option value="${n}" ${n === EVD_STATE.limit ? 'selected' : ''}>最近 ${n} 条</option>`).join('')}</select></label>
          <button class="btn small ghost" type="button" id="evdRefresh">刷新</button>
          <span class="muted small">GET evidence/list?group_id&amp;limit（无分页参数，不做前端假分页）</span>
        </div>
        <div id="evdList">${loadingBlock('证据列表加载中…')}</div>
        <p class="muted small">证据由后端在举报 / 违规带图时保存；后端未提供单条删除接口，页面不提供单条删除，也不伪造该能力。</p>
      </div>
      <div class="panel">
        <h3>证据存储统计 ${scopeTag('global', '全库合计')}</h3>
        <div id="evdStats" class="cards cards-compact"><div class="card"><div class="k">加载中…</div><div class="v" style="font-size:18px">…</div><div class="s">evidence/stats</div></div></div>
        <div id="evdRatio" style="margin-top:12px"></div>
        <p class="muted small">evidence/stats 后端不按群过滤，以上全部为<strong>全部群合计</strong>；清理同样按全库执行。</p>
      </div>`)}
    ${scopeSection('danger', '危险操作', '清理过期证据', 'POST evidence/cleanup 由后端按 keep_days 清理全部群（不区分群）过期证据文件与记录，不可恢复', `
      <div class="panel">
        <div class="row"><button class="btn danger small" type="button" id="evdCleanup">清理过期证据</button>
          <span class="muted small">载荷：{confirm:true}（后端校验 confirm 必须为 true），完成后返回 removed 与最新统计</span></div>
        <p class="muted small">清理范围由后端 evidence keep_days 配置决定，作用于全部群的过期证据文件与数据库记录。</p>
      </div>`)}`;

  $('#evdRefresh')?.addEventListener('click', () => Promise.all([loadList(gid), loadStats()]));
  $('#evdLimit')?.addEventListener('change', (e) => { EVD_STATE.limit = Number(e.target.value) || 50; loadList(gid); });
  // 缩略图筛选：纯前端切换已加载条目的显示范围，不改变请求参数
  $('#evdChips')?.addEventListener('click', (e) => {
    const chip = e.target.closest('[data-evd-filter]');
    if (!chip) return;
    const next = chip.dataset.evdFilter || 'all';
    if (next === EVD_VIEW.filter) return;
    EVD_VIEW.filter = next;
    $('#evdChips')?.querySelectorAll('[data-evd-filter]').forEach(b => {
      const on = b.dataset.evdFilter === next;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    const box = $('#evdList');
    if (box) box.innerHTML = `<div class="rec-sum">
        ${pill(`本次加载 ${(EVD_LAST.rows || []).length} 条`, 'info', { icon: '▣' })}
        ${pill(`带缩略图 ${(EVD_LAST.rows || []).filter(x => x.data_url).length}`, (EVD_LAST.rows || []).some(x => x.data_url) ? 'ok' : '')}
      </div>${evidenceGridHtml(EVD_LAST.rows || [], EVD_VIEW.filter)}`;
  });
  // 列表与统计容器稳定存在，重试按钮用委托绑定（内部内容会被重绘）
  $('#evdList')?.addEventListener('click', (e) => {
    if (e.target.closest('[data-evd-retry="list"]')) loadList(gid);
  });
  $('#evdStats')?.addEventListener('click', (e) => {
    if (e.target.closest('[data-evd-retry="stats"]')) loadStats();
  });
  $('#evdCleanup')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    const ok = await uiConfirm('确认清理过期图片证据？\n后端 evidence/cleanup 会按 keep_days 清理全部群（不区分群）中过期的证据文件与数据库记录，删除后不可恢复。', '清理过期证据', '确认清理', '取消');
    if (!ok) return;
    await withPending(btn, async () => {
      try {
        const r = await apiPost('evidence/cleanup', { confirm: true });
        toast(`已清理 ${r.removed ?? 0} 条过期证据`);
        EVD_STATE.loaded = 0;
        await Promise.all([loadList(gid), loadStats()]);
      } catch (err) { toast(err.message, true); }
    }, '清理中…');
  });

  await Promise.all([loadList(gid), loadStats()]);
}
