/* doc-md.js —— 文档级 Markdown 解析器（零依赖，仅服务「文档中心」整篇阅读）。
 * 与 md.js 的分工（两者互不替代）：
 *  - md.js：模板气泡预览（单行语义、QQ @ 标签），renderMarkdown 保持原样不动；
 *  - 本文件：整篇指南（docs/GUIDE.md）阅读，额外提供标题 anchor id + 目录（TOC）层级数据，
 *    供左侧目录跳转、滚动高亮与搜索过滤使用。
 * 支持：h1-h6 / 段落 / 粗体·斜体·删除线 / 行内代码 / 围栏代码块（带语言）/ 表格（表头+对齐+横向滚动容器）
 *      / 有序·无序·任务列表（缩进嵌套）/ 引用（可嵌套）/ 分隔线 / 安全链接 / 安全图片 / 硬换行。
 * 特殊块：```flow 与 ```mindmap 渲染成「流程图 / 思维导图」卡片：等宽字体原样保留 ASCII 箭头与树结构，
 *        不折行、不丢行，横向滚动发生在卡片自身容器内。
 * 安全：所有原文先 escape 再拼 HTML，禁止任何 HTML 透传；链接只放行 http/https（新窗口 + rel），
 *      图片只放行安全相对路径与 http/https（拒绝 javascript:/data:/.. 穿越/协议相对地址）。
 * 契约：renderDocMarkdown(markdown) → HTML 字符串；extractToc(markdown) → [{ id, level, text }]。
 */

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ESC[c]);

/* 图片地址白名单：安全相对路径（不含 .. 穿越）或 http/https；其它协议一律丢弃 */
function safeImgSrc(src) {
  const s = String(src || '').trim();
  if (!s || /[\u0000-\u001f]/.test(s)) return '';
  if (/^(javascript|data|vbscript|file|blob):/i.test(s)) return '';
  if (s.startsWith('//')) return '';
  if (/^https?:\/\/[^\s"'<>]+$/i.test(s)) return s;
  if (/^[A-Za-z0-9._\-\/%]+$/.test(s) && !s.split('/').includes('..')) return s;
  return '';
}

/* 链接地址白名单：只放行 http/https，其余降级为普通文字（不生成可点击的 a） */
function safeHref(url) {
  const s = String(url || '').trim();
  return /^https?:\/\/[^\s"'<>]+$/i.test(s) ? s : '';
}

/* 行内解析：先抽走行内代码 / 图片 / 链接占位，再 escape 剩余原文，最后应用强调语法并还原占位符。
 * 这样既能防 XSS（没有任何原文直接进 HTML），又能避免代码里的 * _ ~ 被当成语法。 */
function inline(raw) {
  const keep = [];
  const stash = (html) => { keep.push(html); return `\u0000${keep.length - 1}\u0000`; };
  let text = String(raw ?? '').replace(/\u0000/g, '');

  // 1) 行内代码
  text = text.replace(/`([^`\n]+)`/g, (_, code) => stash(`<code class="doc-icode">${esc(code)}</code>`));

  // 2) 图片 ![alt](src "title")
  text = text.replace(/!\[([^\]\n]*)\]\(\s*([^)\s]+)(?:\s+"([^"\n]*)")?\s*\)/g, (_, alt, src, title) => {
    const s = safeImgSrc(src);
    if (!s) return stash(esc(alt || ''));
    const t = title ? ` title="${esc(title)}"` : '';
    return stash(`<img class="doc-img" src="${esc(s)}" alt="${esc(alt || '')}"${t} loading="lazy">`);
  });

  // 3) 链接 [label](url "title")：仅 http/https，其它协议保留文字
  text = text.replace(/\[([^\]\n]+)\]\(\s*([^)\s]+)(?:\s+"([^"\n]*)")?\s*\)/g, (_, label, url, title) => {
    const href = safeHref(url);
    if (!href) return stash(esc(label));
    const t = title ? ` title="${esc(title)}"` : '';
    return stash(`<a class="doc-link" href="${esc(href)}" target="_blank" rel="noopener noreferrer"${t}>${esc(label)}</a>`);
  });

  // 4) 剩余原文整体转义
  let out = esc(text);

  // 5) 强调语法（在已转义文本上做，输出标签是固定白名单）
  out = out.replace(/\*\*([^*\n]+?)\*\*/g, '<strong>$1</strong>');
  out = out.replace(/__([^_\n]+?)__/g, '<strong>$1</strong>');
  out = out.replace(/~~([^~\n]+?)~~/g, '<del>$1</del>');
  out = out.replace(/(^|[^*])\*([^*\n]+?)\*(?!\*)/g, '$1<em>$2</em>');
  out = out.replace(/(^|[^\w])_([^_\n]+?)_(?!\w)/g, '$1<em>$2</em>');

  // 6) 还原占位符
  out = out.replace(/\u0000(\d+)\u0000/g, (_, i) => keep[Number(i)] || '');
  return out;
}

/* 标题纯文本：去掉行内标记，用于 TOC 文案与 anchor 生成 */
function plainText(raw) {
  return String(raw ?? '')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/[*_~]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

/* 稳定 anchor id：按标题文本生成可读 slug（保留中文/英文/数字），重复标题追加 -2、-3…；
 * 同一份文档每次渲染结果完全一致（顺序确定），因此 TOC 与正文锚点天然对齐。 */
function slugify(text, seen) {
  const cleaned = String(text || '').toLowerCase()
    .replace(/[^a-z0-9\u4e00-\u9fff]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 60);
  const base = 'doc-' + (cleaned || 'sec');
  let id = base;
  let n = 2;
  while (seen.has(id)) id = `${base}-${n++}`;
  seen.add(id);
  return id;
}

/* ---------- 表格 ---------- */
/* 拆表格行：支持首尾 | 可省略、\| 转义、行内代码里的 | 不当作分隔符 */
function splitRow(line) {
  let s = String(line || '').trim();
  if (s.startsWith('|')) s = s.slice(1);
  if (s.endsWith('|')) s = s.slice(0, -1);
  const cells = [];
  let cur = '';
  let inCode = false;
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (ch === '\\' && s[i + 1] === '|') { cur += '|'; i++; continue; }
    if (ch === '`') { inCode = !inCode; cur += ch; continue; }
    if (ch === '|' && !inCode) { cells.push(cur.trim()); cur = ''; continue; }
    cur += ch;
  }
  cells.push(cur.trim());
  return cells;
}

/* 表格分隔行：| --- | :---: | ---: |（必须含 |，避免把 --- 分隔线误判成表格） */
function isTableDelim(line) {
  const s = String(line || '').trim();
  if (!s || !s.includes('|') || !s.includes('-')) return false;
  return /^\|?[ \t]*:?-{2,}:?[ \t]*(\|[ \t]*:?-{2,}:?[ \t]*)*\|?$/.test(s);
}

function renderTable(header, aligns, rows) {
  const cellCls = (i) => `ta-${aligns[i] || 'left'}`;
  const th = header.map((c, i) => `<th class="${cellCls(i)}">${inline(c)}</th>`).join('');
  const body = rows.map(r => `<tr>${header.map((_, i) => `<td class="${cellCls(i)}">${inline(r[i] ?? '')}</td>`).join('')}</tr>`).join('');
  // 横向滚动只发生在 .doc-table-wrap 内部，不把整页撑宽
  return `<div class="doc-table-wrap" role="region" aria-label="表格（可横向滚动）" tabindex="0">`
    + `<table class="doc-table"><thead><tr>${th}</tr></thead><tbody>${body}</tbody></table></div>`;
}

/* ---------- 列表（支持缩进嵌套与任务项） ---------- */
function matchListItem(line) {
  const m = String(line || '').match(/^([ \t]*)([-*+]|\d{1,9}[.)])[ \t]+(.*)$/);
  if (!m) return null;
  const indent = m[1].replace(/\t/g, '  ').length;
  const ordered = /\d/.test(m[2]);
  let content = m[3];
  let task = false;
  let checked = false;
  const t = content.match(/^\[([ xX])\][ \t]+(.*)$/);
  if (t) { task = true; checked = t[1].toLowerCase() === 'x'; content = t[2]; }
  return { indent, ordered, content, task, checked };
}

/* 按缩进把连续列表行组织成树：同缩进同类型为兄弟，更深缩进挂到上一项的子列表 */
function parseListBlock(lines, start) {
  const first = matchListItem(lines[start]);
  const root = { ordered: first.ordered, indent: first.indent, items: [] };
  const stack = [root];
  let i = start;
  while (i < lines.length) {
    const m = matchListItem(lines[i]);
    if (!m) break;
    if (m.indent < root.indent) break;
    // 同缩进但列表类型切换（ul ↔ ol）：结束当前列表，交给外层重新起一个列表块
    if (stack.length === 1 && m.indent === root.indent && m.ordered !== root.ordered) break;
    while (stack.length > 1 && m.indent <= stack[stack.length - 1].indent) stack.pop();
    let cur = stack[stack.length - 1];
    if (m.indent > cur.indent) {
      const owner = cur.items[cur.items.length - 1];
      if (!owner) break;
      // 同一父项下、同缩进同类型的连续子项要复用同一个子列表容器（否则每个子项都会新开一个 <ul>）
      let child = owner.children[owner.children.length - 1];
      if (!child || child.indent !== m.indent || child.ordered !== m.ordered) {
        child = { ordered: m.ordered, indent: m.indent, items: [] };
        owner.children.push(child);
      }
      stack.push(child);
      cur = child;
    }
    cur.items.push({ text: m.content, children: [], task: m.task, checked: m.checked });
    i++;
  }
  return { node: root, next: i };
}

function renderListNode(node) {
  const tag = node.ordered ? 'ol' : 'ul';
  const items = node.items.map(it => {
    const kids = it.children.map(renderListNode).join('');
    const body = inline(it.text);
    if (it.task) {
      return `<li class="doc-li-task"><input class="doc-task" type="checkbox" disabled${it.checked ? ' checked' : ''}`
        + ` aria-label="${it.checked ? '已完成' : '未完成'}"><span>${body}</span>${kids}</li>`;
    }
    return `<li>${body}${kids}</li>`;
  }).join('');
  return `<${tag} class="doc-list">${items}</${tag}>`;
}

/* ---------- 围栏代码块 / flow · mindmap 卡片 ---------- */
function renderFence(lang, bodyLines) {
  const lc = String(lang || '').toLowerCase();
  const raw = bodyLines.join('\n');
  // 宽行提示：只有内容可能超出容器宽度时才提示「可横向滚动」（窄屏上让用户知道卡片内还能横滑）
  const wide = bodyLines.some(l => l.length > 72);
  const scrollHint = wide ? ' · 可横向滚动' : '';
  if (lc === 'flow' || lc === 'mindmap') {
    const kind = lc === 'flow' ? '流程图' : '思维导图';
    // 等宽 + white-space:pre：ASCII 箭头/树结构原样保留，行数与原文一致（不丢行），横向滚动在卡片内
    return `<figure class="doc-diagram doc-diagram-${lc}" role="group" aria-label="${kind}（可横向滚动）">`
      + `<figcaption class="doc-diagram-bar"><span class="doc-diagram-kind">${kind}</span>`
      + `<span class="doc-diagram-lang">${lc}</span>`
      + `<span class="doc-diagram-meta">${bodyLines.length} 行 · 等宽保真${scrollHint}</span></figcaption>`
      + `<pre class="doc-diagram-pre" tabindex="0"><code>${esc(raw)}</code></pre></figure>`;
  }
  return `<div class="doc-code"><div class="doc-code-bar"><span class="doc-code-lang">${esc(lang || 'text')}</span>`
    + `<span class="doc-code-meta">${bodyLines.length} 行${scrollHint}</span></div>`
    + `<pre class="doc-code-pre" tabindex="0"><code>${esc(raw)}</code></pre></div>`;
}

/* 段落：行尾两个空格或反斜杠表示硬换行（<br>），其余软换行交给 HTML 折叠为空格 */
function renderParagraph(lines) {
  const parts = lines.map((raw, k) => {
    const hard = /(?: {2,}|\\)$/.test(raw);
    const text = hard ? raw.replace(/ {2,}$/, '').replace(/\\$/, '') : raw;
    const html = inline(text);
    return hard && k < lines.length - 1 ? html + '<br>' : html;
  });
  return `<p class="doc-p">${parts.join('\n')}</p>`;
}

/* 判断某一行是否是「块级起始行」（用于段落收集时提前结束） */
function isBlockStart(lines, idx) {
  const line = lines[idx];
  if (/^[ \t]{0,3}(```+|~~~+)[ \t]*[\w+#.-]*[ \t]*$/.test(line)) return true;
  if (/^[ \t]{0,3}#{1,6}[ \t]+/.test(line)) return true;
  if (/^[ \t]{0,3}([-*_])([ \t]*\1){2,}[ \t]*$/.test(line)) return true;
  if (/^[ \t]{0,3}>/.test(line)) return true;
  if (matchListItem(line)) return true;
  if (line.includes('|') && idx + 1 < lines.length && isTableDelim(lines[idx + 1])) return true;
  return false;
}

/* 块级解析：行扫描，产出 HTML 片段，并把标题写入 ctx.toc（与正文共用同一份 slug 序列） */
function renderBlocks(lines, ctx, depth) {
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];

    // 空行：块分隔
    if (!line.trim()) { i++; continue; }

    // 围栏代码块（``` 或 ~~~）：围栏内原样保留，不解析任何语法、不丢行
    const fence = line.match(/^[ \t]{0,3}(```+|~~~+)[ \t]*([\w+#.-]*)[ \t]*$/);
    if (fence) {
      const marker = fence[1][0] === '`' ? '`' : '~';
      const closeRe = new RegExp('^[ \\t]{0,3}' + marker + '{3,}[ \\t]*$');
      const body = [];
      i++;
      while (i < lines.length && !closeRe.test(lines[i])) { body.push(lines[i]); i++; }
      if (i < lines.length) i++; // 跳过结束围栏
      out.push(renderFence(fence[2] || '', body));
      continue;
    }

    // 标题：h1-h6 + 稳定 anchor id + TOC 条目
    const h = line.match(/^[ \t]{0,3}(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$/);
    if (h) {
      const level = h[1].length;
      const raw = h[2];
      const plain = plainText(raw) || `第 ${ctx.toc.length + 1} 节`;
      const id = slugify(plain, ctx.seen);
      ctx.toc.push({ id, level, text: plain });
      out.push(`<h${level} id="${id}" class="doc-h doc-h${level}" tabindex="-1">${inline(raw)}</h${level}>`);
      i++;
      continue;
    }

    // 分隔线
    if (/^[ \t]{0,3}([-*_])([ \t]*\1){2,}[ \t]*$/.test(line)) {
      out.push('<hr class="doc-hr">');
      i++;
      continue;
    }

    // 引用：同前缀连续行合并，内部按块级解析（支持嵌套）
    if (/^[ \t]{0,3}>/.test(line)) {
      const buf = [];
      while (i < lines.length && /^[ \t]{0,3}>/.test(lines[i])) {
        buf.push(lines[i].replace(/^[ \t]{0,3}>[ \t]?/, ''));
        i++;
      }
      const inner = depth >= 6
        ? `<p class="doc-p">${buf.map(inline).join('<br>')}</p>`
        : renderBlocks(buf, ctx, depth + 1);
      out.push(`<blockquote class="doc-quote">${inner}</blockquote>`);
      continue;
    }

    // 表格：当前行含 | 且下一行是分隔行
    if (line.includes('|') && i + 1 < lines.length && isTableDelim(lines[i + 1])) {
      const header = splitRow(line);
      const aligns = splitRow(lines[i + 1]).map(a => {
        const s = a.trim();
        if (/^:-+:$/.test(s)) return 'center';
        if (/^-+:$/.test(s)) return 'right';
        return 'left';
      });
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].trim() && lines[i].includes('|')) { rows.push(splitRow(lines[i])); i++; }
      out.push(renderTable(header, aligns, rows));
      continue;
    }

    // 列表（有序 / 无序 / 任务，含缩进嵌套）
    if (matchListItem(line)) {
      const { node, next } = parseListBlock(lines, i);
      out.push(renderListNode(node));
      i = next;
      continue;
    }

    // 段落：收集到空行或下一个块起始行为止
    const para = [];
    while (i < lines.length && lines[i].trim()) {
      if (para.length && isBlockStart(lines, i)) break;
      para.push(lines[i]);
      i++;
    }
    if (!para.length) { i++; continue; }
    out.push(renderParagraph(para));
  }
  return out.join('');
}

/* 解析缓存：TOC 与正文通常连续取两次，同一份文本只解析一次 */
let memo = { src: null, res: null };

function parseDoc(markdown) {
  const src = String(markdown ?? '');
  if (memo.src === src && memo.res) return memo.res;
  const ctx = { seen: new Set(), toc: [] };
  const html = renderBlocks(src.replace(/\r\n?/g, '\n').split('\n'), ctx, 0);
  const res = { html, toc: ctx.toc };
  memo = { src, res };
  return res;
}

/* 渲染整篇文档正文 HTML（所有原文已 escape；flow/mindmap 输出专用卡片） */
export function renderDocMarkdown(markdown) {
  return parseDoc(markdown).html;
}

/* 提取目录：返回 [{ id, level, text }]，id 与正文标题 anchor 一一对应 */
export function extractToc(markdown) {
  return parseDoc(markdown).toc.map(t => ({ ...t }));
}

export default renderDocMarkdown;
