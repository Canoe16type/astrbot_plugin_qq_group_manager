"""GUIDE 与文档中心共用的正文组件样式。"""

DOC_CSS = r"""
.doc{flex:1;min-width:0;max-width:900px;background:var(--pan);border:1px solid var(--line);border-radius:14px;padding:28px 38px 54px;box-shadow:0 10px 30px #173a4a0d}
.doc h1{font-size:28px;line-height:1.3;margin:6px 0 20px;color:var(--ink);letter-spacing:-.025em}
.doc h2{font-size:20px;line-height:1.4;margin:46px 0 12px;padding-top:18px;border-top:2px solid var(--acc);color:var(--ink);scroll-margin-top:16px}
.doc h3{font-size:15.5px;margin:14px 0 9px;color:var(--ink);scroll-margin-top:16px}
.doc .subdivider{height:0;border-top:1px dashed var(--dim);opacity:.75;margin:30px 0 0}
.doc h4,.doc h5,.doc h6{font-size:13px;margin:15px 0 6px;color:var(--ink)}
.doc p{margin:10px 0}
.doc ul,.doc ol{margin:10px 0 10px 23px;padding:0}
.doc li{margin:4px 0}
.doc blockquote{margin:14px 0;padding:10px 14px;border-left:3px solid var(--acc);background:var(--soft);color:var(--dim);border-radius:0 7px 7px 0}
.doc .alert{margin:14px 0;padding:12px 14px;border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:8px;background:var(--soft)}
.doc .alert-title{font-weight:700;color:var(--acc);margin-bottom:5px}
.doc .alert-warning,.doc .alert-caution{border-left-color:#e0a33a}
.doc .alert-warning .alert-title,.doc .alert-caution .alert-title{color:#e0a33a}
.doc .alert-body{font-size:12.5px;line-height:1.75;color:var(--ink2)}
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
.doc th{background:var(--soft);color:var(--ink);font-weight:600;position:sticky;top:0;z-index:1}
.doc tbody tr:nth-child(even){background:var(--soft)}
.doc a{color:var(--acc);text-decoration:none;cursor:pointer}
.doc a:hover{text-decoration:underline}
.doc hr{border:0;border-top:1px solid var(--line);margin:22px 0}
.doc{padding:20px 18px 36px;border-radius:9px}
.doc h1{font-size:21px}
.doc h2{font-size:17px}
.doc.doc-embed{--ink:var(--tx);--pan:var(--panel);flex:none;max-width:none;background:transparent;border:0;border-radius:0;padding:0;box-shadow:none}

"""
