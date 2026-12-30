/* 轻量 Markdown 渲染器：仅用于模板“群聊里的样子”预览。
 * 支持：标题(#)、粗体(**)、斜体(*)、删除线(~~)、行内代码(`)、代码块(```)、
 * 无序/有序列表、引用(>)、分隔线(---)、安全链接(http/https)、换行、QQ @ 标签。
 * 所有原始文本先 escape，再按白名单标签生成 HTML，禁止透传任意 HTML。
 */
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ESC[c]);

function inline(raw) {
  let text = String(raw ?? '');
  const codes = [];
  // 行内代码先抽成占位符，避免里面的 * _ 被当成语法
  text = text.replace(/`([^`\n]+)`/g, (_, code) => { codes.push(code); return `\u0000C${codes.length - 1}\u0000`; });
  let out = esc(text);
  // QQ 官方 Markdown @ 标签（支持文档里的 <qqbot-at-user id="..." /> 和旧式 <@openid>）
  out = out.replace(/&lt;qqbot-at-user\s+id=(?:&quot;|')([^&\s]+?)(?:&quot;|')\s*\/&gt;/g, '<span class="md-mention">@成员</span>');
  out = out.replace(/&lt;@!?([^&\s>]+)&gt;/g, '<span class="md-mention">@成员</span>');
  // 安全链接：只放行 http/https，其他协议按普通文字显示
  out = out.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, (_, label, url) =>
    `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${label}</a>`);
  out = out.replace(/\*\*([^*\n]+?)\*\*/g, '<strong>$1</strong>');
  out = out.replace(/__([^_\n]+?)__/g, '<strong>$1</strong>');
  out = out.replace(/~~([^~\n]+?)~~/g, '<del>$1</del>');
  out = out.replace(/(^|[^*])\*([^*\n]+?)\*(?!\*)/g, '$1<em>$2</em>');
  out = out.replace(/\u0000C(\d+)\u0000/g, (_, i) => `<code>${esc(codes[Number(i)] || '')}</code>`);
  return out;
}

export function renderMarkdown(src) {
  const lines = String(src ?? '').replace(/\r\n?/g, '\n').split('\n');
  const html = [];
  let i = 0;
  let paragraph = [], listType = '', listItems = [], quote = [];

  const flushParagraph = () => {
    if (!paragraph.length) return;
    html.push(`<p>${paragraph.map(inline).join('<br>')}</p>`);
    paragraph = [];
  };
  const flushList = () => {
    if (!listItems.length) return;
    html.push(`<${listType}>${listItems.map(x => `<li>${inline(x)}</li>`).join('')}</${listType}>`);
    listItems = []; listType = '';
  };
  const flushQuote = () => {
    if (!quote.length) return;
    html.push(`<blockquote>${quote.map(inline).join('<br>')}</blockquote>`);
    quote = [];
  };
  const flushAll = () => { flushParagraph(); flushList(); flushQuote(); };

  while (i < lines.length) {
    const line = lines[i];
    // ``` 代码块
    const fence = line.match(/^\s*```([\w-]*)\s*$/);
    if (fence) {
      flushAll();
      const body = [];
      i++;
      while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) { body.push(lines[i]); i++; }
      i++; // 跳过结束 ```
      html.push(`<pre><code>${esc(body.join('\n'))}</code></pre>`);
      continue;
    }
    if (!line.trim()) { flushAll(); i++; continue; }
    const h = line.match(/^\s*(#{1,6})\s+(.+?)\s*#*\s*$/);
    if (h) { flushAll(); const lv = Math.min(6, h[1].length); html.push(`<h${lv}>${inline(h[2])}</h${lv}>`); i++; continue; }
    if (/^\s*([-*_])\s*\1\s*\1[\s\1]*$/.test(line)) { flushAll(); html.push('<hr>'); i++; continue; }
    const q = line.match(/^\s*>\s?(.*)$/);
    if (q) { flushParagraph(); flushList(); quote.push(q[1]); i++; continue; }
    const ul = line.match(/^\s*[-*+]\s+(.+)$/);
    if (ul) { flushParagraph(); flushQuote(); if (listType && listType !== 'ul') flushList(); listType = 'ul'; listItems.push(ul[1]); i++; continue; }
    const ol = line.match(/^\s*\d+[.)]\s+(.+)$/);
    if (ol) { flushParagraph(); flushQuote(); if (listType && listType !== 'ol') flushList(); listType = 'ol'; listItems.push(ol[1]); i++; continue; }
    flushList(); flushQuote();
    paragraph.push(line);
    i++;
  }
  flushAll();
  return html.join('');
}

export default renderMarkdown;
