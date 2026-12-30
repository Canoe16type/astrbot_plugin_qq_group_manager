/* pages/docs.js —— 文档中心（全局作用域）：只读阅读插件内置指南 docs/GUIDE.md。
 * 数据来源：GET guide → { ok:true, title, markdown, updated_at }（后端读取 docs/GUIDE.md 并限大小）。
 * 渲染：doc-md.js 的 renderDocMarkdown() 生成正文、extractToc() 生成目录；零第三方依赖。
 * 布局：桌面 = 顶部文档信息/搜索栏 + 左侧粘性目录（可折叠层级）+ 右侧长阅读正文（max-width 适中）；
 *      ≤760px = 目录收进可开关的折叠面板，正文单列；表格/代码块/flow·mindmap 卡片只在自身容器内横向滚动。
 * 交互：目录点击跳转 + 滚动高亮当前章节（active/aria-current）；搜索过滤目录并高亮正文命中标题；
 *      移动端目录开关；折叠/展开全部层级；回到顶部。
 * 状态：加载骨架 / 错误重试 / 空文档；切页保留搜索词与目录折叠状态（DOC_STATE 模块级）。
 * 约束：不直接 fetch / localStorage，请求统一走 api.js 的 apiGet（AstrBot Plugin Page Bridge），
 *      确认类交互不涉及原生弹窗。
 */
import { apiGet } from '../api.js';
import { esc } from '../ui.js';
import { renderDocMarkdown, extractToc } from '../doc-md.js';

/* 本页模块级状态：切页回来时保留搜索词、目录折叠状态与移动端目录开关，正文每次重新拉取保证最新 */
const DOC_STATE = {
  q: '',                 // 目录搜索关键词
  collapsed: new Set(),  // 已折叠的目录节点 id（含子级的标题）
  collapsible: [],       // 当前文档中「有子级」的目录节点 id（折叠全部用）
  tocOpen: false,        // 移动端目录面板是否展开
  activeId: '',          // 当前滚动高亮章节 id
  toc: [],               // 最近一次解析出的目录
  reqSeq: 0,             // 请求代次：重试/切页后丢弃过期响应
  unbindScroll: null,    // 滚动监听清理函数
  searchTimer: 0,        // 搜索输入防抖定时器
  doc: 'guide',          // 当前文档 id（由 docs/list 动态提供）
  docs: [],              // 文档中心全部文档 [{id,title,file}]
};

/* ---------- 骨架与空/错状态 ---------- */
const SKELETON = `<div class="docs-skel" role="status" aria-live="polite" aria-label="文档加载中">
  <span class="t"></span><span></span><span class="m"></span><span class="s"></span><span></span><span class="m"></span><span class="s"></span>
</div>`;
const TOC_SKELETON = `<div class="docs-toc-skel" aria-hidden="true"><span></span><span class="s"></span><span></span><span class="s"></span><span></span></div>`;

/* ---------- 页面骨架（与数据无关，重试时整体重建，保证监听器不重复叠加） ---------- */
function shellHtml() {
  return `<div class="page-title"><h2>文档中心</h2><p>只读阅读插件内置指南 docs/GUIDE.md：目录跳转、标题搜索与流程图/思维导图卡片</p></div>
  <section class="docs-shell" id="docsShell" aria-label="文档中心">
    <div class="docs-bar">
      <div class="docs-bar-id">
        <span class="docs-bar-k">当前文档</span>
        <b class="docs-bar-title" id="docsDocTitle">正在读取指南…</b>
        <span class="badge" id="docsUpdated">更新时间加载中</span>
        <div class="docs-doc-tabs" role="tablist" aria-label="文档切换">
          ${(DOC_STATE.docs.length ? DOC_STATE.docs : [{id:'guide',title:'完全指南'}]).map(d => `<button type="button" class="docs-doc-tab${DOC_STATE.doc === d.id ? ' active' : ''}" role="tab" aria-selected="${DOC_STATE.doc === d.id}" data-doc-tab="${esc(d.id)}">${esc(d.title)}</button>`).join('')}
        </div>
      </div>
      <div class="docs-bar-tools">
        <button class="btn small ghost docs-toc-toggle" id="docsTocToggle" type="button" aria-expanded="false" aria-controls="docsToc">目录</button>
        <label class="docs-search">
          <span class="docs-search-k">搜索</span>
          <input id="docsSearch" type="search" placeholder="搜索目录标题，回车跳到第一处" autocomplete="off" value="${esc(DOC_STATE.q)}">
          <button class="docs-search-clear${DOC_STATE.q ? '' : ' hidden'}" id="docsSearchClear" type="button" aria-label="清空搜索">×</button>
        </label>
        <span class="docs-hit" id="docsHitCount" role="status" aria-live="polite"></span>
      </div>
    </div>
    <div class="docs-body">
      <nav class="docs-toc${DOC_STATE.tocOpen ? ' is-open' : ''}" id="docsToc" aria-label="文档目录">${TOC_SKELETON}</nav>
      <div class="docs-main">
        <article class="docs-article" id="docsArticle" tabindex="-1">${SKELETON}</article>
      </div>
    </div>
    <button class="docs-top-btn hidden" id="docsTopBtn" type="button" title="回到顶部">↑ 顶部</button>
  </section>`;
}

/* ---------- 目录树：按标题层级建树（h1 为根，h2/h3… 逐级挂到最近的更浅标题下） ---------- */
function buildTocTree(toc) {
  const root = { level: 0, children: [] };
  const stack = [root];
  for (const item of toc) {
    while (stack.length > 1 && stack[stack.length - 1].level >= item.level) stack.pop();
    const node = { id: item.id, level: item.level, text: item.text, children: [] };
    stack[stack.length - 1].children.push(node);
    stack.push(node);
  }
  return root.children;
}

/* 收集「有子级」的节点 id（折叠全部/展开全部只作用于这些节点） */
function collectCollapsible(nodes, out = []) {
  for (const n of nodes) {
    if (n.children.length) { out.push(n.id); collectCollapsible(n.children, out); }
  }
  return out;
}

/* 生成目录 HTML：搜索时只保留命中项及其祖先链，并强制展开；无搜索词时按 DOC_STATE.collapsed 折叠 */
function tocTreeHtml(nodes, q, matched) {
  const out = [];
  for (const n of nodes) {
    const child = tocTreeHtml(n.children, q, matched);
    const selfMatch = !q || matched.has(n.id);
    const keep = !q || selfMatch || child.kept;
    if (!keep) continue;
    const hasKids = n.children.length > 0;
    const collapsed = !q && DOC_STATE.collapsed.has(n.id);
    const caret = hasKids
      ? `<button type="button" class="docs-toc-caret${collapsed ? ' is-collapsed' : ''}" data-toc-toggle="${esc(n.id)}" aria-expanded="${collapsed ? 'false' : 'true'}" aria-label="${collapsed ? '展开子目录' : '折叠子目录'}">▾</button>`
      : '<span class="docs-toc-caret is-leaf" aria-hidden="true"></span>';
    const item = `<button type="button" class="docs-toc-item lv${n.level}${q && selfMatch ? ' is-match' : ''}${q && !selfMatch ? ' is-ancestor' : ''}" data-anchor="${esc(n.id)}" title="${esc(n.text)}">${esc(n.text)}</button>`;
    const kids = hasKids && child.html && !collapsed ? `<div class="docs-toc-children">${child.html}</div>` : '';
    out.push(`<div class="docs-toc-node" data-node="${esc(n.id)}"><div class="docs-toc-row">${caret}${item}</div>${kids}</div>`);
  }
  return { html: out.join(''), kept: out.length > 0 };
}

/* 目录渲染（搜索/折叠/切页回来都走这里，只重绘目录，不动正文） */
function renderToc(v) {
  const box = v.querySelector('#docsToc');
  if (!box) return;
  const q = DOC_STATE.q.trim();
  const needle = q.toLowerCase();
  const matched = q ? new Set(DOC_STATE.toc.filter(t => t.text.toLowerCase().includes(needle)).map(t => t.id)) : new Set();
  const tree = buildTocTree(DOC_STATE.toc);
  DOC_STATE.collapsible = collectCollapsible(tree, []);
  const allCollapsed = DOC_STATE.collapsible.length > 0 && DOC_STATE.collapsible.every(id => DOC_STATE.collapsed.has(id));
  const { html } = tocTreeHtml(tree, q, matched);
  const emptyText = q ? '没有匹配的目录标题' : '本文没有可跳转的标题';
  box.innerHTML = `<div class="docs-toc-head">
      <span class="docs-toc-k">目录</span>
      <span class="docs-toc-count">${DOC_STATE.toc.length} 项</span>
      <button type="button" class="btn small ghost" data-toc-fold="1" aria-pressed="${allCollapsed ? 'true' : 'false'}">${allCollapsed ? '展开全部' : '折叠全部'}</button>
    </div>
    <div class="docs-toc-list">${html || `<div class="docs-toc-empty">${esc(emptyText)}</div>`}</div>`;
  if (DOC_STATE.activeId) markActive(v, DOC_STATE.activeId);
}

/* ---------- 高亮 ---------- */
/* 当前章节高亮：TOC 上 active + aria-current，并把该条目滚进目录可视区（不滚动整页） */
function markActive(v, id) {
  DOC_STATE.activeId = id || '';
  const box = v.querySelector('#docsToc');
  if (!box || !id) return;
  box.querySelectorAll('.docs-toc-item').forEach(b => {
    const on = b.dataset.anchor === id;
    b.classList.toggle('active', on);
    if (on) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current');
  });
  const cur = box.querySelector('.docs-toc-item.active');
  if (cur && box.scrollHeight > box.clientHeight + 4) {
    const r = cur.getBoundingClientRect();
    const br = box.getBoundingClientRect();
    if (r.top < br.top + 8) box.scrollTop -= (br.top + 8 - r.top);
    else if (r.bottom > br.bottom - 8) box.scrollTop += (r.bottom - br.bottom + 8);
  }
}

/* 搜索高亮：正文中命中的标题加 .doc-hit（明显的底色标记），清空搜索后立即移除 */
function highlightArticle(v) {
  const art = v.querySelector('#docsArticle');
  if (!art) return;
  const needle = DOC_STATE.q.trim().toLowerCase();
  art.querySelectorAll('.doc-h.doc-hit').forEach(el => el.classList.remove('doc-hit'));
  if (!needle) return;
  art.querySelectorAll('.doc-h').forEach(el => {
    if ((el.textContent || '').toLowerCase().includes(needle)) el.classList.add('doc-hit');
  });
}

/* 搜索相关 UI 同步：输入框、清空按钮、命中计数、正文高亮 */
function syncSearchUi(v) {
  const input = v.querySelector('#docsSearch');
  const clear = v.querySelector('#docsSearchClear');
  const hit = v.querySelector('#docsHitCount');
  if (input && input.value !== DOC_STATE.q) input.value = DOC_STATE.q;
  if (clear) clear.classList.toggle('hidden', !DOC_STATE.q);
  if (hit) {
    const q = DOC_STATE.q.trim();
    if (!q) { hit.textContent = ''; hit.classList.remove('is-empty'); }
    else {
      const n = DOC_STATE.toc.filter(t => t.text.toLowerCase().includes(q.toLowerCase())).length;
      hit.textContent = n ? `目录匹配 ${n} 项` : '目录无匹配';
      hit.classList.toggle('is-empty', !n);
    }
  }
  highlightArticle(v);
}

/* 搜索词变化：重绘目录 + 同步 UI（输入防抖，避免每个字符都重建目录） */
function applySearch(v) {
  renderToc(v);
  syncSearchUi(v);
}

/* ---------- 锚点跳转 ---------- */
/* 跳转到标题：直接定位（instant），标题已有 scroll-margin-top 抵消吸顶栏高度；随后同步 active */
function scrollToAnchor(v, id) {
  const el = document.getElementById(id);
  if (!el) return;
  if (typeof el.scrollIntoView === 'function') el.scrollIntoView({ block: 'start' });
  // 读屏/键盘焦点跟随标题，但不让浏览器再次滚动（preventScroll）
  try { el.focus({ preventScroll: true }); } catch (_) { /* 旧浏览器忽略 */ }
  markActive(v, id);
}

/* 移动端目录面板开关（桌面端按钮隐藏，目录始终可见） */
function syncTocToggle(v) {
  const btn = v.querySelector('#docsTocToggle');
  const box = v.querySelector('#docsToc');
  if (btn) {
    btn.setAttribute('aria-expanded', DOC_STATE.tocOpen ? 'true' : 'false');
    btn.textContent = DOC_STATE.tocOpen ? '收起目录' : '目录';
  }
  if (box) box.classList.toggle('is-open', DOC_STATE.tocOpen);
}

/* ---------- 滚动联动：回到顶部按钮显隐 + 当前章节高亮 ---------- */
function bindScrollSpy(v) {
  if (DOC_STATE.unbindScroll) { DOC_STATE.unbindScroll(); DOC_STATE.unbindScroll = null; }
  let raf = 0;
  const onScroll = () => { if (!raf) raf = requestAnimationFrame(compute); };
  const cleanup = () => {
    window.removeEventListener('scroll', onScroll);
    window.removeEventListener('resize', onScroll);
    if (raf) { cancelAnimationFrame(raf); raf = 0; }
  };
  const compute = () => {
    raf = 0;
    // 页面被切走（#view 已被其他页面重建，文档壳不在 DOM 里）：自动解绑，避免滚动监听泄漏到别的页面
    const art = v.querySelector('#docsArticle');
    if (!art || !v.isConnected) {
      cleanup();
      if (DOC_STATE.unbindScroll === cleanup) DOC_STATE.unbindScroll = null;
      return;
    }
    const top = window.scrollY || document.documentElement.scrollTop || 0;
    const topBtn = v.querySelector('#docsTopBtn');
    if (topBtn) topBtn.classList.toggle('hidden', top < 360);
    const list = Array.from(art.querySelectorAll('.doc-h'));
    if (!list.length) return;
    const threshold = 120; // 吸顶栏 + 少量余量：标题进入该线以下视为「当前章节」
    let cur = list[0].id;
    for (const h of list) {
      if (h.getBoundingClientRect().top <= threshold) cur = h.id; else break;
    }
    // 滚到页面底部时（最后一章到不了顶部），高亮最后一个标题更符合直觉
    const doc = document.documentElement;
    if (window.innerHeight + top >= doc.scrollHeight - 2) cur = list[list.length - 1].id;
    if (cur !== DOC_STATE.activeId) markActive(v, cur);
  };
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onScroll);
  DOC_STATE.unbindScroll = cleanup;
  compute();
}

/* ---------- 交互绑定（只绑在本次骨架新建的节点上，重试重建不会重复叠加） ---------- */
function bindChrome(v, ctx) {
  const tocBox = v.querySelector('#docsToc');
  const input = v.querySelector('#docsSearch');
  const clear = v.querySelector('#docsSearchClear');
  const topBtn = v.querySelector('#docsTopBtn');
  const toggle = v.querySelector('#docsTocToggle');

  // 目录：点击条目跳转 / 折叠子级 / 折叠全部
  tocBox?.addEventListener('click', (e) => {
    const fold = e.target.closest('[data-toc-fold]');
    if (fold) {
      const allCollapsed = DOC_STATE.collapsible.length > 0 && DOC_STATE.collapsible.every(id => DOC_STATE.collapsed.has(id));
      if (allCollapsed) DOC_STATE.collapsed.clear();
      else DOC_STATE.collapsible.forEach(id => DOC_STATE.collapsed.add(id));
      renderToc(v);
      return;
    }
    const caret = e.target.closest('[data-toc-toggle]');
    if (caret) {
      const id = caret.dataset.tocToggle;
      if (DOC_STATE.collapsed.has(id)) DOC_STATE.collapsed.delete(id); else DOC_STATE.collapsed.add(id);
      renderToc(v);
      return;
    }
    const item = e.target.closest('.docs-toc-item');
    if (!item || !item.dataset.anchor) return;
    scrollToAnchor(v, item.dataset.anchor);
  });

  // 移动端目录开关
  toggle?.addEventListener('click', () => {
    DOC_STATE.tocOpen = !DOC_STATE.tocOpen;
    syncTocToggle(v);
  });

  // 清空搜索（按钮 × 与 Esc 共用）
  const resetSearch = () => {
    DOC_STATE.q = '';
    if (input) input.value = '';
    applySearch(v);
    input?.focus();
  };

  // 搜索：输入防抖过滤目录 + 高亮正文；回车跳到第一个命中；Esc 清空
  input?.addEventListener('input', () => {
    clearTimeout(DOC_STATE.searchTimer);
    DOC_STATE.searchTimer = setTimeout(() => {
      // 输入框已随切页/重试被移除时不再处理，避免把旧关键词写回状态
      if (!input || !input.isConnected) return;
      DOC_STATE.q = (input.value || '').trim();
      applySearch(v);
    }, 120);
  });
  input?.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { e.preventDefault(); resetSearch(); return; }
    if (e.key !== 'Enter') return;
    e.preventDefault();
    DOC_STATE.q = (input.value || '').trim();
    applySearch(v);
    // 优先跳到第一个「真正命中」的目录项（祖先链节点不是命中项，跳过）
    const first = v.querySelector('#docsToc .docs-toc-item.is-match') || v.querySelector('#docsToc .docs-toc-item');
    if (first && first.dataset.anchor) scrollToAnchor(v, first.dataset.anchor);
  });
  clear?.addEventListener('click', () => resetSearch());

  // 回到顶部
  topBtn?.addEventListener('click', () => {
    try { window.scrollTo({ top: 0, behavior: 'auto' }); } catch (_) { window.scrollTo(0, 0); }
    DOC_STATE.activeId = '';
    const first = v.querySelector('#docsToc .docs-toc-item');
    if (first) markActive(v, first.dataset.anchor);
  });

  // 供后续重试保留引用（ctx 未使用，只为保持页面契约签名一致）
  void ctx;
}

/* ---------- 错误 / 空文档 ---------- */
function showError(v, ctx, msg) {
  const art = v.querySelector('#docsArticle');
  const toc = v.querySelector('#docsToc');
  const hit = v.querySelector('#docsHitCount');
  DOC_STATE.toc = [];
  if (hit) hit.textContent = '';
  if (toc) toc.innerHTML = '<div class="docs-toc-empty">目录不可用（文档未加载）</div>';
  if (art) {
    art.innerHTML = `<div class="docs-err" role="alert">
        <div class="docs-err-k">指南加载失败</div>
        <div class="docs-err-msg">${esc(msg || '未知错误')}</div>
        <div class="docs-err-hint muted small">接口：GET guide（读取插件内 docs/GUIDE.md）。请确认插件后端包含该接口后重试。</div>
        <button class="btn" id="docsRetry" type="button">重试</button>
      </div>`;
    art.querySelector('#docsRetry')?.addEventListener('click', () => { render(v, ctx); });
  }
  const u = v.querySelector('#docsUpdated');
  if (u) { u.textContent = '加载失败'; u.classList.add('err'); }
}

function showEmpty(v) {
  const art = v.querySelector('#docsArticle');
  const toc = v.querySelector('#docsToc');
  DOC_STATE.toc = [];
  if (toc) toc.innerHTML = '<div class="docs-toc-empty">目录为空</div>';
  if (art) {
    art.innerHTML = `<div class="docs-empty">
        <div class="docs-empty-k">文档内容为空</div>
        <div class="muted small">后端返回的 markdown 是空字符串，请检查对应文档文件是否被清空。</div>
      </div>`;
  }
}

/* ---------- 页面入口 ---------- */
export async function render(v, ctx) {
  const seq = ++DOC_STATE.reqSeq;
  DOC_STATE.activeId = '';
  // 先获取文档列表再渲染标签栏（否则首次渲染只会画出默认的“完全指南”一个标签）
  try {
    const dl = await apiGet('docs/list');
    if (dl && Array.isArray(dl.docs) && dl.docs.length) {
      DOC_STATE.docs = dl.docs;
      if (!DOC_STATE.docs.some(d => d.id === DOC_STATE.doc)) DOC_STATE.doc = DOC_STATE.docs[0].id || 'guide';
    }
  } catch (_) { /* docs/list 不可用时回退当前文档 */ }
  if (seq !== DOC_STATE.reqSeq) return;
  v.innerHTML = shellHtml();
  v.querySelectorAll('[data-doc-tab]').forEach(btn => {
    btn.addEventListener('click', () => {
      const nd = btn.getAttribute('data-doc-tab') || 'guide';
      if (nd === DOC_STATE.doc) return;
      DOC_STATE.doc = nd;
      DOC_STATE.q = ''; DOC_STATE.tocOpen = false;
      render(v, ctx);
    });
  });
  bindChrome(v, ctx);
  syncTocToggle(v);
  try {
    const res = await apiGet('guide', { doc: DOC_STATE.doc });
    // 过期响应（已重试或已切到别的页面，文档壳 #docsArticle 已不在）直接丢弃
    if (seq !== DOC_STATE.reqSeq || !v.querySelector('#docsArticle')) return;
    if (!res || typeof res.markdown !== 'string') throw new Error('后端返回缺少 markdown 字段');

    const md = res.markdown;
    const toc = extractToc(md);
    const title = String(res.title || '').trim() || (toc[0] && toc[0].text) || '内置指南';
    const titleEl = v.querySelector('#docsDocTitle');
    if (titleEl) titleEl.textContent = title;
    const upEl = v.querySelector('#docsUpdated');
    if (upEl) {
      upEl.classList.remove('err');
      upEl.textContent = res.updated_at ? `更新于 ${res.updated_at}` : '更新时间未知';
      upEl.title = res.updated_at ? `文档更新时间：${res.updated_at}（后端按 docs/GUIDE.md 修改时间返回）` : '后端未返回 updated_at';
    }

    if (!md.trim()) { showEmpty(v); return; }

    const html = renderDocMarkdown(md);
    DOC_STATE.toc = toc;
    const art = v.querySelector('#docsArticle');
    if (art) art.innerHTML = html;
    renderToc(v);
    syncSearchUi(v);
    // 初始高亮第一章
    if (toc.length) markActive(v, toc[0].id);
    bindScrollSpy(v);
  } catch (e) {
    if (seq !== DOC_STATE.reqSeq) return;
    showError(v, ctx, e && e.message ? e.message : String(e));
  }
}
