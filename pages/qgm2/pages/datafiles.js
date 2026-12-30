/* pages/datafiles.js —— 数据文件页（全局作用域）。
 * 职责：插件数据目录内文件清单（GET /data_files）总览与清理——单个删除（POST /data_file/delete，confirm:true）、
 *   一键清空（POST /data_files/clear，confirm:true）；删除活动数据库文件（qgm2.sqlite3 / -wal / -shm）后端会清空重建空库，
 *   前端必须给出强警告确认。所有写操作走 uiConfirm（禁止原生 confirm）并防重复提交。
 * 契约：export async function render(v, ctx)；ctx = { S, navigate, renderPage }。
 */
import { apiGet, apiPost } from '../api.js';
import { $, esc, fmtTime, fmtBytes, toast, uiConfirm, pill, statCard, chipBar, skeletonBlock, errorState, emptyState, withPending } from '../ui.js';
import { scopeSection } from '../scope.js';

/* 分类中文名与展示顺序（与后端 core/datafiles.category_of 的 6 类一一对应） */
const CATS = [
  { id: 'database', label: '数据库', icon: '▤', tone: 'warn' },
  { id: 'logs', label: '日志', icon: '≡', tone: 'info' },
  { id: 'backups', label: '备份', icon: '⧉', tone: 'ok' },
  { id: 'evidence', label: '证据', icon: '▣', tone: '' },
  { id: 'templates', label: '模板', icon: '✉', tone: '' },
  { id: 'other', label: '其他', icon: '·', tone: '' },
];
const CAT_MAP = Object.fromEntries(CATS.map(c => [c.id, c]));

/* 活动数据库文件：删除即触发“清空全部数据文件 + 重建空库”（与后端 is_db_path 完全一致） */
const DB_FILES = new Set(['qgm2.sqlite3', 'qgm2.sqlite3-wal', 'qgm2.sqlite3-shm']);
const isDbPath = (p) => DB_FILES.has(String(p || '').replace(/\\/g, '/'));

/* 页面级筛选条件（模块级保留：切页再回来仍保持搜索词与分类筛选） */
const DF = { q: '', cat: 'all', importResult: null };

export async function render(v, ctx) {
  v.innerHTML = `<div class="page-title"><h2>数据文件</h2><p>插件数据目录内的数据库 / 日志 / 备份 / 证据 / 模板文件：可查看体积、按分类筛选、单个删除或一键清空（清空后自动重建空数据库）</p></div>
    ${scopeSection('global', '全局', '数据文件', '全局作用域：与机器人/群选择无关',
      `<div class="panel">${skeletonBlock(8)}</div>`)}`;
  let data, mig = { ok: false };
  try {
    [data, mig] = await Promise.all([
      apiGet('data_files'),
      apiGet('migration/v1_status').catch(() => ({ ok: false }))
    ]);
  } catch (e) {
    v.innerHTML = `<div class="page-title"><h2>数据文件</h2><p>插件数据目录文件清单与清理（全局作用域）</p></div>
      <div class="panel">${errorState(e.message || '读取数据文件失败', 'data-retry')}</div>`;
    $('#view [data-retry]')?.addEventListener('click', () => render(v, ctx));
    return;
  }
  const files = Array.isArray(data.files) ? data.files : [];
  const count = Number(data.count ?? files.length);
  const totalSize = Number(data.total_size || 0);
  const limMb = Number(data.storage_limit_mb || 0);
  const limText = limMb > 0 ? ` / 上限 ${fmtBytes(Number(data.storage_limit_bytes || 0))}` : '（未设置上限）';
  const quotaTone = data.over_limit ? 'err' : (limMb > 0 && totalSize > limMb * 1024 * 1024 * 0.8 ? 'warn' : 'ok');
  const cats = data.categories && typeof data.categories === 'object' ? data.categories : {};

  v.innerHTML = `<div class="page-title"><h2>数据文件</h2><p>插件数据目录内的数据库 / 日志 / 备份 / 证据 / 模板文件：可查看体积、按分类筛选、单个删除或一键清空（清空后自动重建空数据库）</p></div>
    ${scopeSection('global', '全局', '数据文件总览', '全局作用域：与机器人/群选择无关，删除操作影响全部群的数据',
    `<div class="panel df-import-panel">
      <div class="df-import-head"><h3>1.x 旧版数据导入</h3>
        ${mig.done ? pill('已迁移', 'ok') : (mig.old_dir_detected ? pill('检测到旧数据目录', 'info') : pill('未迁移', ''))}
      </div>
      <p class="muted small">支持上传旧版 1.20.x 备份 <b>.zip</b>，或选择旧版数据目录（<code>data/plugin_data/astrbot_plugin_qq_group_manager/</code>）内的 <b>.json / .jsonl</b> 文件（可多选）。后端会自动识别并映射群、成员、设置、群规、模板、判定、申诉、词库等到 2.0 数据库；<b>只补缺失，不覆盖已有 2.0 数据</b>，旧文件不会被删除。</p>
      <div class="df-import-row">
        <input id="dfV1Files" type="file" multiple accept=".zip,.json,.jsonl,.log" hidden>
        <button type="button" class="btn small" id="dfV1Pick">选择旧版备份 / 数据文件</button>
        <span id="dfV1Picked" class="muted small">未选择文件</span>
        <button type="button" class="btn primary small" id="dfV1Upload" disabled>上传并自动映射</button>
      </div>
      <div id="dfV1Status" class="df-v1-status muted small">${
        (DF.importResult || mig.summary)
          ? `上次导入结果：群 ${esc((DF.importResult || mig.summary).groups ?? 0)} · 成员 ${esc((DF.importResult || mig.summary).members ?? 0)} · 设置 ${esc((DF.importResult || mig.summary).settings ?? 0)} · 群规 ${esc((DF.importResult || mig.summary).rules ?? 0)} · 模板 ${esc((DF.importResult || mig.summary).templates ?? 0)} · 判定 ${esc((DF.importResult || mig.summary).verdicts ?? 0)} · 申诉 ${esc((DF.importResult || mig.summary).appeals ?? 0)}`
          : (mig.old_dir_detected ? '检测到本机旧数据目录，首次启动会自动迁移；也可以在此手动上传旧备份补导。' : '尚未导入旧版数据。上传后会自动适配，无需手动改格式。')
      }</div>
    </div>
    <div class="cards df-cards">
      ${statCard({ k: '文件总数', v: count, sub: `共 ${count} 个文件`, icon: '▤', tone: 'info' })}
      ${statCard({ k: '总大小', v: fmtBytes(totalSize), sub: `${totalSize} 字节${limText}${data.over_limit ? ' · 已超限，后台将自动清理' : ''}`, icon: '◈', tone: quotaTone })}
    </div>
    <div class="panel df-cat-panel">
      <h3>分类统计</h3>
      <div class="df-cats">${CATS.map(c => {
        const st = cats[c.id] || { count: 0, size: 0 };
        return `<div class="df-cat" data-cat="${esc(c.id)}">
          <span class="df-cat-ic" aria-hidden="true">${c.icon}</span>
          <span class="df-cat-k">${esc(c.label)}</span>
          <span class="df-cat-n">${esc(st.count)} 个</span>
          <span class="df-cat-s muted small">${esc(fmtBytes(st.size))}</span>
        </div>`;
      }).join('')}</div>
    </div>
    <div class="panel df-list-panel">
      <div class="df-toolbar">
        <label class="ss-search df-search"><span class="ss-search-ic" aria-hidden="true">⌕</span>
          <input id="dfQ" type="search" placeholder="搜索路径 / 文件名" value="${esc(DF.q)}" aria-label="搜索数据文件">
        </label>
        <div class="df-acts">
          <button type="button" class="btn ghost small" id="dfReload">刷新</button>
          <button type="button" class="btn danger small" id="dfClear" ${count ? '' : 'disabled'}>一键清空全部数据文件</button>
        </div>
      </div>
      <div id="dfChips" class="df-chips"></div>
      <div id="dfStat" class="muted small df-stat"></div>
      <div id="dfList" class="df-list"></div>
      <div class="danger-zone df-danger-zone">
        <details class="mini-fold">
          <summary>危险操作说明</summary>
          <div class="danger-body">
            <div class="muted small">「一键清空全部数据文件」会删除日志 / 备份 / 证据 / 模板 / 数据库并重建空数据库，不可恢复；删除主数据库 qgm2.sqlite3 会触发同样的清空重建；-wal 会先 checkpoint 合并再移除；-shm 是可自动重建的临时索引。操作前建议先在系统页创建备份。</div>
          </div>
        </details>
      </div>
    </div>`)}`;

  /* 列表 + 统计 + 分类筛选（只重绘内部容器，搜索框焦点不丢失） */
  function paint() {
    const list = $('#dfList'), stat = $('#dfStat'), chips = $('#dfChips');
    if (!list) return;
    const q = DF.q.trim().toLowerCase();
    const shown = files.filter(f => {
      if (DF.cat !== 'all' && f.category !== DF.cat) return false;
      if (!q) return true;
      return String(f.path || '').toLowerCase().includes(q) || String(f.name || '').toLowerCase().includes(q);
    });
    chips.innerHTML = chipBar([{ id: 'all', label: '全部', count: files.length },
      ...CATS.map(c => ({ id: c.id, label: c.label, count: Number((cats[c.id] || {}).count || 0) }))],
      DF.cat, 'data-df-cat', { ariaLabel: '数据文件分类筛选' });
    const shownSize = shown.reduce((n, f) => n + (Number(f.size) || 0), 0);
    stat.textContent = `显示 ${shown.length} / 总 ${files.length} 个文件，合计 ${fmtBytes(shownSize)}${q ? ` · 搜索「${DF.q.trim()}」` : ''}`;
    if (!files.length) {
      list.innerHTML = emptyState('暂无数据文件', '插件数据目录目前为空；插件运行后会生成数据库、日志等文件',
        '<button class="btn small ghost" type="button" data-df-reload>刷新</button>', '◌');
      list.querySelector('[data-df-reload]')?.addEventListener('click', () => render(v, ctx));
      return;
    }
    if (!shown.length) {
      list.innerHTML = emptyState('没有匹配的数据文件', q ? `没有匹配「${DF.q.trim()}」的文件，试试清空搜索或切回「全部」` : '该分类下暂无文件',
        '<button class="btn small ghost" type="button" data-df-reset>清空搜索与筛选</button>', '◌');
      list.querySelector('[data-df-reset]')?.addEventListener('click', () => {
        DF.q = ''; DF.cat = 'all';
        const inp = $('#dfQ'); if (inp) inp.value = '';
        paint();
      });
      return;
    }
    // 稳定排序：按分类顺序 → 路径（后端已按路径排序，这里只保证分类内聚）
    const order = new Map(CATS.map((c, i) => [c.id, i]));
    const rows = [...shown].sort((a, b) => (order.get(a.category) ?? 9) - (order.get(b.category) ?? 9)
      || String(a.path || '').localeCompare(String(b.path || '')));
    list.innerHTML = `<div class="df-head" aria-hidden="true"><span>文件</span><span>分类</span><span>大小</span><span>修改时间</span><span>操作</span></div>`
      + rows.map(f => {
        const c = CAT_MAP[f.category] || CAT_MAP.other;
        const role = f.db_role || '';
        const roleMeta = { main: { label: '主数据库', tone: 'warn', icon: '▤', btn: '清空重建' }, wal: { label: 'WAL 预写日志', tone: 'info', icon: '◫', btn: '合并并删除' }, shm: { label: '共享内存索引', tone: '', icon: '◇', btn: '删除' } }[role] || null;
        return `<div class="df-row${role === 'main' ? ' is-db' : ''}" data-path="${esc(f.path)}">
          <div class="df-file"><div class="df-name mono">${esc(f.name || String(f.path || '').split('/').pop())}</div>
            <div class="df-path muted small mono">${esc(f.path || '')}</div>
            ${roleMeta ? `<div class="df-path small">${esc(f.description || '')}</div>` : ''}
            ${role === 'main' ? `<span class="df-db-note">${esc(f.warning || '删除将清空全部数据文件并重建空库')}</span>` : ''}
            ${role === 'wal' || role === 'shm' ? `<span class="df-path muted small">${esc(f.warning || '')}</span>` : ''}
          </div>
          <div class="df-c">${roleMeta ? pill(roleMeta.label, roleMeta.tone, { icon: roleMeta.icon }) : pill(c.label, c.tone, { icon: c.icon })}</div>
          <div class="df-size mono">${esc(fmtBytes(f.size))}</div>
          <div class="df-time small">${esc(fmtTime(Number(f.mtime) ? Number(f.mtime) * 1000 : f.mtime))}</div>
          <div class="df-op"><button type="button" class="btn danger small" data-df-del="${esc(f.path)}" data-db-role="${esc(role)}">${esc(roleMeta ? roleMeta.btn : '删除')}</button></div>
        </div>`;
      }).join('');
  }

  paint();

  // 搜索 + 分类筛选 + 刷新
  $('#dfQ')?.addEventListener('input', (e) => { DF.q = e.target.value || ''; paint(); });
  $('#dfChips')?.addEventListener('click', (e) => {
    const b = e.target.closest('[data-df-cat]'); if (!b) return;
    DF.cat = b.dataset.dfCat || 'all'; paint();
  });
  $('#dfReload')?.addEventListener('click', () => render(v, ctx));

  // 1.x 旧版数据上传：读取文件为 base64 → POST migration/v1_upload（后端自动解压/识别/映射）
  let v1Selected = [];
  const v1Input = $('#dfV1Files'), v1Pick = $('#dfV1Pick'), v1Up = $('#dfV1Upload'), v1Picked = $('#dfV1Picked');
  v1Pick?.addEventListener('click', () => v1Input?.click());
  v1Input?.addEventListener('change', () => {
    v1Selected = [...(v1Input.files || [])];
    if (v1Picked) v1Picked.textContent = v1Selected.length ? `已选择 ${v1Selected.length} 个文件（${fmtBytes(v1Selected.reduce((n, f) => n + (f.size || 0), 0))}）` : '未选择文件';
    if (v1Up) v1Up.disabled = !v1Selected.length;
  });
  const readFileB64 = (file) => new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onload = () => { const s = String(fr.result || ''); resolve(s.includes(',') ? s.split(',')[1] : s); };
    fr.onerror = () => reject(new Error('读取文件失败'));
    fr.readAsDataURL(file);
  });
  v1Up?.addEventListener('click', async () => {
    if (!v1Selected.length) return;
    const ok = await uiConfirm(`将上传 ${v1Selected.length} 个旧版数据文件/备份并自动映射到 2.0：\n已有 2.0 数据不会被覆盖，只补缺失项；旧文件不会被删除。\n数据量较大时处理可能需要几秒，确定继续吗？`, '导入旧版 1.x 数据', '上传并映射');
    if (!ok) return;
    await withPending(v1Up, async () => {
      try {
        const payload = [];
        for (const f of v1Selected) payload.push({ name: f.name, data: await readFileB64(f) });
        const r = await apiPost('migration/v1_upload', { files: payload });
        DF.importResult = r.summary || {};
        const sm = DF.importResult;
        toast(`旧版数据导入完成：成员 ${sm.members ?? 0} / 设置 ${sm.settings ?? 0} / 判定 ${sm.verdicts ?? 0}`);
        await render(v, ctx);
      } catch (err) { toast(err.message || '旧版数据上传失败', true); }
    }, '上传并映射中…');
  });

  // 单个删除：uiConfirm 确认 → POST data_file/delete {path, confirm:true}；数据库文件给出强警告
  const listEl = $('#dfList');
  listEl?.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-df-del]'); if (!btn || btn.disabled) return;
    const path = btn.dataset.dfDel || '';
    const role = btn.dataset.dbRole || '';
    let msg, title, okLabel;
    if (role === 'main') {
      msg = `「${path}」是主数据库，包含全部群设置、成员档案、群规、词库、模板、判定/申诉、审计日志等数据！\n确认后将【清空全部数据文件并重建空数据库】，所有数据不可恢复，建议先在系统页创建备份。\n确定仍要继续吗？`;
      title = '危险：删除主数据库并重建空库'; okLabel = '清空并重建';
    } else if (role === 'wal') {
      msg = `「${path}」是 SQLite WAL 预写日志，包含尚未合并进主库的最近事务。\n确认后会先执行 checkpoint 将这些事务合并回主库，再移除 WAL 文件；不会清空业务数据。`;
      title = '合并 WAL 并删除'; okLabel = '合并并删除';
    } else if (role === 'shm') {
      msg = `「${path}」是 SQLite 共享内存索引，仅用于临时加速，不保存业务数据。\n删除后 SQLite 会自动重建，不会清空业务数据。`;
      title = '删除共享内存索引'; okLabel = '删除';
    } else {
      msg = `确定删除数据文件「${path}」？此操作不可恢复。`; title = '删除数据文件'; okLabel = '删除';
    }
    const ok = await uiConfirm(msg, title, okLabel);
    if (!ok) return;
    await withPending(btn, async () => {
      try {
        const r = await apiPost('data_file/delete', { path, confirm: true });
        const freed = fmtBytes(r && r.freed);
        if (r && r.database_reset) toast(`已删除 ${r.deleted ?? 0} 个文件（${freed}），数据库已重建为空库`);
        else if (r && r.message) toast(r.message);
        else toast(`已删除「${(r && r.path) || path}」，释放 ${freed}`);
        await render(v, ctx);
      } catch (err) { toast(err.message || '删除失败', true); }
    }, '删除中…');
  });

  // 一键清空全部数据文件：强确认 → POST data_files/clear {confirm:true}
  $('#dfClear')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    if (btn.disabled) return;
    const ok = await uiConfirm(`将删除插件数据目录内的全部数据文件（日志 / 备份 / 证据 / 模板 / 数据库），并重建一个空数据库。\n当前共 ${count} 个文件、${fmtBytes(totalSize)}。\n此操作不可恢复，确定继续吗？`,
      '危险：一键清空全部数据文件', '清空并重建');
    if (!ok) return;
    await withPending(btn, async () => {
      try {
        const r = await apiPost('data_files/clear', { confirm: true });
        toast(`已删除 ${r.deleted ?? 0} 个文件，释放 ${fmtBytes(r.freed)}${r.database_reset ? '，数据库已重建为空库' : ''}`);
        await render(v, ctx);
      } catch (err) { toast(err.message || '清空失败', true); }
    }, '清空中…');
  });
}
