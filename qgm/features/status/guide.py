"""把 docs/GUIDE.md 渲染成自包含 HTML。

不依赖第三方 Markdown 库，保持插件零额外依赖；只实现 GUIDE 用到的
标题、段落、列表、引用、代码块、表格、链接等子集。
"""

from __future__ import annotations

import html
import re
from pathlib import Path

_CSS = """
:host{--bg:#e9f1f6;--pan:#f7fbfd;--ink:#20343f;--ink2:#415965;--dim:#6d8390;--line:#d5e2ea;--acc:#278f87;--soft:#e6f0f5;--pre:#e8f1f6;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
:host([data-theme="dark"]){--bg:#0f1a22;--pan:#14232c;--ink:#e5f0f5;--ink2:#b8ccd6;--dim:#8298a5;--line:#29404d;--acc:#56c7bb;--soft:#1a2c36;--pre:#10212a}
*{box-sizing:border-box}:host,.gbody{display:block;margin:0;padding:0;background:var(--bg);color:var(--ink2)}
.gbody{font:14.5px/1.85 system-ui,-apple-system,"Segoe UI","PingFang SC",sans-serif}
.layout{display:flex;align-items:flex-start;max-width:1240px;margin:0 auto;padding:28px 32px;gap:38px}
.toc{position:sticky;top:18px;flex:0 0 220px;max-height:calc(100vh - 36px);overflow:auto;border-right:1px solid var(--line);padding:0 18px 30px 0}
.toc-title{font-size:11px;font-weight:700;letter-spacing:.1em;color:var(--dim);margin:0 0 10px}
.toc ul{list-style:none;margin:0;padding:0}.toc li{margin:1px 0}.toc a{display:block;cursor:pointer;color:var(--dim);text-decoration:none;font-size:11px;line-height:1.5;padding:4px 7px;border-radius:5px}
.toc a:hover{background:var(--soft);color:var(--ink)}.toc a.active{background:var(--soft);color:var(--acc);font-weight:600;box-shadow:inset 2px 0 0 var(--acc)}.toc ul ul a{padding-left:20px;font-size:10.5px}
.doc{flex:1;min-width:0;max-width:900px;background:var(--pan);border:1px solid var(--line);border-radius:14px;padding:28px 38px 54px;box-shadow:0 10px 30px #173a4a0d}
.doc h1{font-size:28px;line-height:1.3;margin:6px 0 20px;color:var(--ink);letter-spacing:-.025em}
.doc h2{font-size:20px;line-height:1.4;margin:46px 0 12px;padding-top:18px;border-top:2px solid var(--acc);color:var(--ink);scroll-margin-top:16px}
.doc h3{font-size:15.5px;margin:14px 0 9px;color:var(--ink);scroll-margin-top:16px}.doc .subdivider{height:0;border-top:1px dashed var(--dim);opacity:.75;margin:30px 0 0}
.doc h4,.doc h5,.doc h6{font-size:13px;margin:15px 0 6px;color:var(--ink)}
.doc p{margin:10px 0}.doc ul,.doc ol{margin:10px 0 10px 23px;padding:0}.doc li{margin:4px 0}
.doc blockquote{margin:14px 0;padding:10px 14px;border-left:3px solid var(--acc);background:var(--soft);color:var(--dim);border-radius:0 7px 7px 0}
.doc .alert{margin:14px 0;padding:12px 14px;border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:8px;background:var(--soft)}
.doc .alert-title{font-weight:700;color:var(--acc);margin-bottom:5px}.doc .alert-warning,.doc .alert-caution{border-left-color:#e0a33a}.doc .alert-warning .alert-title,.doc .alert-caution .alert-title{color:#e0a33a}.doc .alert-body{font-size:12.5px;line-height:1.75;color:var(--ink2)}
.doc .mindmap{margin:16px 0;padding:16px 18px;border:1px solid var(--line);border-radius:10px;background:linear-gradient(160deg,var(--soft2),var(--soft));overflow:auto}
.doc .mindmap-root{display:inline-block;padding:7px 12px;border:1px solid var(--acc);border-radius:8px;background:var(--soft2);color:var(--acc);font-weight:700;margin-bottom:10px}
.doc .mindmap-tree{list-style:none;margin:0;padding-left:18px;border-left:1px dashed var(--line)}
.doc .mindmap-tree li{position:relative;padding:4px 0 4px 18px}
.doc .mindmap-tree li:before{content:"";position:absolute;left:0;top:19px;width:12px;border-top:1px dashed var(--line)}
.doc .mindmap-node{display:inline-block;padding:4px 8px;border:1px solid var(--line);border-radius:6px;background:var(--soft);color:var(--ink2);font-size:12px;line-height:1.5}
.doc .mindmap-tree ul{padding-left:18px}
.doc .flow{display:flex;flex-direction:column;align-items:stretch;gap:0;margin:18px 0;padding:18px;border:1px solid var(--line);border-radius:14px;background:linear-gradient(165deg,var(--soft2),var(--soft));box-shadow:inset 0 1px 0 rgba(255,255,255,.03)}
.doc .flow-node{width:fit-content;max-width:min(100%,560px);margin:0 auto;padding:9px 20px;border:1px solid color-mix(in srgb,var(--acc) 45%,var(--line));border-radius:999px;background:color-mix(in srgb,var(--acc) 8%,var(--soft));color:var(--ink);font-size:12.5px;font-weight:650;line-height:1.55;text-align:center;box-shadow:0 4px 14px rgba(0,0,0,.08)}
.doc .flow-arrow{height:24px;margin:2px 0;text-align:center;color:var(--acc);font-size:14px;line-height:24px;position:relative}
.doc .flow-arrow:before{content:"";position:absolute;left:50%;top:0;bottom:10px;border-left:1px dashed color-mix(in srgb,var(--acc) 55%,transparent)}
.doc .flow-branches{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:8px;width:100%;max-width:680px;margin:3px auto 8px;padding:2px 0}
.doc .flow-branch{padding:8px 11px;border:1px solid var(--line);border-radius:9px;background:var(--soft);color:var(--ink2);font-size:11.5px;line-height:1.55;overflow-wrap:anywhere;border-left:3px solid var(--acc)}
.doc .flow-branch.tone-ok{border-left-color:#3fbf8f;color:#8fe0c2}
.doc .flow-branch.tone-pending{border-left-color:#e0a33a;color:#f0c879}
.doc .flow-branch.tone-bad{border-left-color:#e06464;color:#f29a9a}
.doc code{font-family:var(--mono);font-size:12px;background:var(--soft);border:1px solid var(--line);border-radius:4px;padding:1px 5px}
.doc pre{margin:12px 0;padding:12px 14px;background:var(--pre);border:1px solid var(--line);border-radius:8px;overflow:auto}
.doc pre code{border:0;background:transparent;padding:0;font-size:12px;line-height:1.6}
.doc table{width:100%;border-collapse:collapse;margin:12px 0;font-size:12.5px;display:block;overflow:auto}
.doc th,.doc td{border:1px solid var(--line);padding:7px 9px;text-align:left;vertical-align:top;min-width:80px;word-break:break-word}
.doc th{background:var(--soft);color:var(--ink);font-weight:600;position:sticky;top:0;z-index:1}.doc tbody tr:nth-child(even){background:var(--soft)}.doc a{color:var(--acc);text-decoration:none;cursor:pointer}.doc a:hover{text-decoration:underline}
.doc hr{border:0;border-top:1px solid var(--line);margin:22px 0}
.search{position:sticky;top:0;z-index:2;background:var(--bg);padding:0 0 10px}.doc-meta{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:0 0 18px;padding-bottom:12px;border-bottom:1px solid var(--line);font-size:10px;color:var(--dim)}.doc-meta span{padding:2px 7px;border:1px solid var(--line);border-radius:99px;background:var(--soft)}.doc-meta .accent{color:var(--acc);border-color:var(--acc)}#backtop{position:fixed;right:24px;bottom:24px;width:30px;height:30px;border-radius:99px;border:1px solid var(--line);background:var(--pan);color:var(--ink2);cursor:pointer;box-shadow:0 4px 14px #173a4a14;display:none;z-index:5}.search input{width:100%;border:1px solid var(--line);background:var(--pan);border-radius:8px;padding:8px 10px;color:var(--ink);outline:none;font:12px system-ui}
.search input:focus{border-color:var(--acc)}
@media(max-width:820px){.layout{display:block;padding:16px}.toc{position:static;max-height:190px;border-right:0;border-bottom:1px solid var(--line);padding:0 0 10px;margin-bottom:12px}.doc{padding:20px 18px 36px;border-radius:9px}.doc h1{font-size:21px}.doc h2{font-size:17px}}
"""



from .doc_style import DOC_CSS

# 单一来源：从整页 CSS 中去掉 .doc 组件规则，再追加共享规则。
_CSS = re.sub(r"(?m)\.doc(?:\.[\w-]+)?(?:\s+[^{]+)?\{[^}]*\}", "", _CSS).strip() + "\n" + DOC_CSS

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_OL_RE = re.compile(r"^\s*\d+\.\s+(.*)$")
_UL_RE = re.compile(r"^\s*[-*+]\s+(.*)$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$")


def _guide_path() -> Path:
    return Path(__file__).resolve().parents[3] / "docs" / "GUIDE.md"


def _slugify(text: str) -> str:
    """GitHub 风格 slug：删标点、空格转短横线，保留中文。"""
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("`", "").strip().lower()
    text = re.sub(r"[^0-9a-z\u4e00-\u9fff\- ]", "", text)
    text = text.replace(" ", "-").strip("-")
    return text or "section"


def _inline(s: str) -> str:
    """行内：保护 code，再转义，最后恢复安全标签。"""
    codes: list[str] = []

    def code(m):
        codes.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00{len(codes)-1}\x00"

    s = re.sub(r"`([^`]+)`", code, s)
    s = html.escape(s, quote=False)
    s = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", r'<img alt="\1" src="\2">', s)

    def _link(m):
        label, url = m.group(1), m.group(2)
        if url.startswith("#"):
            return f'<a data-anchor="{url[1:]}" role="link" tabindex="0">{label}</a>'
        return f'<a href="{url}" rel="noopener">{label}</a>'

    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", _link, s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", s)
    for i, c in enumerate(codes):
        s = s.replace(f"\x00{i}\x00", c)
    return s


def _split_row(line: str) -> list[str]:
    """切表格行：不切开反引号里的 |，并支持 \\| 转义。"""
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    cells, buf, in_code, i = [], [], False, 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line) and line[i + 1] == "|":
            buf.append("|")
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
            buf.append(ch)
        elif ch == "|" and not in_code:
            cells.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    return cells


def _render_flow(text: str) -> str:
    """把 ASCII 流程图转成紧凑节点、箭头和分支网格。"""
    body = []
    branches = []

    def flush_branches():
        nonlocal branches
        if branches:
            body.append('<div class="flow-branches">' + "".join(branches) + '</div>')
            branches = []

    def tone(line: str) -> str:
        if any(x in line for x in ("不违规", "拒绝", "结束", "不支持")):
            return "tone-ok"
        if any(x in line for x in ("低置信", "待办", "疑似")):
            return "tone-pending"
        if any(x in line for x in ("违规", "处罚", "禁言", "驳回")):
            return "tone-bad"
        return "tone-info"

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line == "│":
            continue
        if line == "▼":
            flush_branches()
            body.append('<div class="flow-arrow">↓</div>')
            continue
        line = re.sub(r"^[├└]─+\s*", "", line)
        if "→" in line:
            branches.append(f'<div class="flow-branch {tone(line)}">{html.escape(line)}</div>')
        else:
            flush_branches()
            body.append(f'<div class="flow-node">{html.escape(line)}</div>')
    flush_branches()
    return '<div class="flow">' + "".join(body) + '</div>'


def _render_mindmap(text: str) -> str:
    """把 ├─/└─ 文本树转换成嵌套 HTML 导图，而不是显示 ASCII 字符。"""
    root = {"label": "", "children": []}
    stack = [(0, root)]
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        m = re.match(r"^((?:│  |   )*)(?:├─|└─)\s*(.+)$", line)
        if not m:
            if not root["label"]:
                root["label"] = line.strip()
            else:
                root["children"].append({"label": line.strip(), "children": []})
            continue
        prefix, label = m.group(1), m.group(2).strip()
        depth = len(prefix) // 3 + 1
        node = {"label": label, "children": []}
        while len(stack) > 1 and stack[-1][0] >= depth:
            stack.pop()
        stack[-1][1]["children"].append(node)
        stack.append((depth, node))

    def render(items):
        return '<ul class="mindmap-tree">' + "".join(
            f'<li><span class="mindmap-node">{html.escape(x["label"])}</span>'
            + (render(x["children"]) if x["children"] else "") + "</li>"
            for x in items
        ) + "</ul>"

    return (f'<div class="mindmap"><div class="mindmap-root">{html.escape(root["label"])}</div>'
            + render(root["children"]) + "</div>")


def _render_markdown(text: str) -> tuple[str, str]:
    lines = text.splitlines()
    out: list[str] = []
    toc: list[tuple[int, str, str]] = []
    _used_ids: set[str] = set()
    i, hid = 0, 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        # 围栏代码
        m = re.match(r"^\s*```(.*)$", line)
        if m:
            buf = []
            i += 1
            while i < len(lines) and not re.match(r"^\s*```", lines[i]):
                buf.append(lines[i])
                i += 1
            i += 1
            lang = m.group(1).strip().lower()
            body = html.escape("\n".join(buf))
            if lang in ("mindmap", "mind-map"):
                out.append(_render_mindmap("\n".join(buf)))
            elif lang == "flow":
                out.append(_render_flow("\n".join(buf)))
            else:
                out.append(f"<pre><code>{body}</code></pre>")
            continue
        # 标题
        m = _HEADING_RE.match(line)
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()
            hid += 1
            base = _slugify(title)
            anchor = base
            k = 2
            while anchor in _used_ids:
                anchor = f"{base}-{k}"
                k += 1
            _used_ids.add(anchor)
            if level in (2, 3):
                toc.append((level, title, anchor))
            out.append(f'<h{level} id="{anchor}">{_inline(title)}</h{level}>')
            i += 1
            continue
        # 分隔线
        if re.match(r"^\s*---+\s*$", line):
            out.append("<hr>")
            i += 1
            continue
        # 表格
        if "|" in line and i + 1 < len(lines) and _TABLE_SEP_RE.match(lines[i + 1]):
            head = _split_row(line)
            i += 2
            rows = []
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_split_row(lines[i]))
                i += 1
            out.append("<table><thead><tr>" + "".join(f"<th>{_inline(x)}</th>" for x in head) + "</tr></thead><tbody>")
            for row in rows:
                out.append("<tr>" + "".join(f"<td>{_inline(x)}</td>" for x in row) + "</tr>")
            out.append("</tbody></table>")
            continue
        # 引用
        if line.lstrip().startswith(">"):
            buf = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                buf.append(lines[i].lstrip()[1:].strip())
                i += 1
            alert = None
            if buf and buf[0].startswith("[!"):
                mm = re.match(r"^\[!(TIP|NOTE|WARNING|CAUTION|IMPORTANT)\]\s*(.*)$", buf[0])
                if mm:
                    alert = mm.group(1).lower()
                    buf[0] = mm.group(2)
                    if not buf[0]:
                        buf = buf[1:]
            if alert:
                labels = {"tip": "提示", "note": "说明", "warning": "警告",
                          "caution": "注意", "important": "重要"}
                out.append(f'<div class="alert alert-{alert}"><div class="alert-title">{labels[alert]}</div>'
                           f'<div class="alert-body">{"<br>".join(_inline(x) for x in buf)}</div></div>')
            else:
                out.append(f"<blockquote>{_inline(' '.join(buf))}</blockquote>")
            continue
        # 无序列表
        if _UL_RE.match(line):
            items = []
            while i < len(lines) and _UL_RE.match(lines[i]):
                items.append(_UL_RE.match(lines[i]).group(1))
                i += 1
            out.append("<ul>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + "</ul>")
            continue
        # 有序列表
        if _OL_RE.match(line):
            items = []
            while i < len(lines) and _OL_RE.match(lines[i]):
                items.append(_OL_RE.match(lines[i]).group(1))
                i += 1
            out.append("<ol>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + "</ol>")
            continue
        # 段落
        buf = [line.strip()]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(r"^\s*(```|#{1,6}\s|[-*+]\s|\d+\.\s|>)", lines[i]) and not (i + 1 < len(lines) and _TABLE_SEP_RE.match(lines[i + 1])):
            buf.append(lines[i].strip())
            i += 1
        out.append(f"<p>{_inline(' '.join(buf))}</p>")
    groups: list[tuple[tuple[int, str, str], list[tuple[int, str, str]]]] = []
    for item in toc:
        if item[0] == 2 or not groups:
            groups.append((item, []))
        else:
            groups[-1][1].append(item)
    toc_parts = ["<ul>"]
    for h2, children in groups:
        toc_parts.append(f'<li><a href="#{h2[2]}" data-anchor="{h2[2]}" role="link" tabindex="0">{html.escape(h2[1])}</a>')
        if children:
            toc_parts.append("<ul>" + "".join(
                f'<li><a href="#{a}" data-anchor="{a}" role="link" tabindex="0">{html.escape(t)}</a></li>' for _, t, a in children
            ) + "</ul>")
        toc_parts.append("</li>")
    toc_parts.append("</ul>")
    body_html = "\n".join(out).replace("<h3 ", '<div class="subdivider"></div>\n<h3 ')
    return body_html, "".join(toc_parts)


_cache: dict[tuple[int, int, str], str] = {}


def render_guide(theme: str = "light") -> str:
    theme = "dark" if str(theme).lower() == "dark" else "light"
    path = _guide_path()
    st = path.stat()
    key = (st.st_mtime_ns, st.st_size, theme)
    cached = _cache.get(key)
    if cached is not None:
        return cached
    html_text = _render_uncached(theme)
    _cache.clear()
    _cache[key] = html_text
    return html_text


def _render_uncached(theme: str) -> str:
    text = _guide_path().read_text(encoding="utf-8")
    body, toc = _render_markdown(text)
    import re as _re
    m = _re.search(r"当前版本\*\*([0-9.]+)\*\*", text)
    ver = m.group(1) if m else ""
    meta = f'<div class="doc-meta"><span class="accent">QQ 官机群管手册</span><span>版本 {html.escape(ver) if ver else "当前"}</span><span>适用 AstrBot 4.24.1+</span></div>'
    return f"""<!doctype html>
<html lang="zh-CN" data-theme="{theme}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>群管使用指南</title><style>{_CSS}</style></head>
<body><div class="gbody"><div class="layout"><aside class="toc"><div class="search"><input id="guide-search" placeholder="搜索目录…"></div><div class="toc-title">目录</div>{toc}</aside><main class="doc">{meta}{body}</main></div></div></body></html>"""
