"""帮助中心文档中心：白名单 Markdown 文档，按需渲染并缓存。"""
from __future__ import annotations

import html
import re
from pathlib import Path

from .guide import _render_markdown
from .doc_style import DOC_CSS

ROOT = Path(__file__).resolve().parents[3]

# key: (分组, 标题, 源文件, 来源标签)
DOCS: dict[str, tuple[str, str, str, str]] = {
    "guide": ("使用", "完整手册", "docs/GUIDE.md", "docs/GUIDE.md"),
    "operations": ("使用", "操作入口", "docs/OPERATIONS.md", "docs/OPERATIONS.md"),
    "support": ("排障", "支持与反馈", "SUPPORT.md", "SUPPORT.md"),
    "security": ("排障", "安全策略", "SECURITY.md", "SECURITY.md"),
    "contributing": ("开发", "参与贡献", "CONTRIBUTING.md", "CONTRIBUTING.md"),
    "conduct": ("开发", "行为准则", "CODE_OF_CONDUCT.md", "CODE_OF_CONDUCT.md"),
    "mit": ("许可", "MIT 许可证", "docs/MIT.md", "LICENSE + docs/MIT.md"),
    "sources": ("许可", "词库来源", "lexicons/SOURCES.md", "lexicons/SOURCES.md"),
    "disclaimer": ("许可", "词库免责声明", "lexicons/DISCLAIMER.md", "lexicons/DISCLAIMER.md"),
    "notices": ("许可", "第三方许可证", "lexicons/THIRD_PARTY_NOTICES.md", "lexicons/THIRD_PARTY_NOTICES.md"),
}

GROUPS = ("使用", "排障", "开发", "许可")
_cache: dict[tuple[str, int, int], tuple[str, str, str]] = {}


def nav() -> list[dict]:
    out = []
    for group in GROUPS:
        items = [
            {"key": k, "title": v[1]}
            for k, v in DOCS.items()
            if v[0] == group
        ]
        if items:
            out.append({"group": group, "items": items})
    return out


def _strip_external_links(body: str) -> str:
    # 沙箱内不跳外链；保留文字，去掉可点击的 http(s) 链接。
    body = re.sub(r'<a[^>]+href="https?://[^"]*"[^>]*>(.*?)</a>', r"<span>\1</span>", body, flags=re.S)
    # 远程图片不加载，只显示占位文本。
    body = re.sub(r'<img[^>]*alt="([^"]*)"[^>]*>', r"[图片：\1]", body)
    body = re.sub(r"<img[^>]*>", "[图片]", body)
    return body


def render_doc(key: str) -> dict | None:
    meta = DOCS.get(str(key))
    if not meta:
        return None
    _, title, rel, source = meta
    path = (ROOT / rel).resolve()
    try:
        path.relative_to(ROOT)
    except ValueError:
        return None
    try:
        st = path.stat()
        raw = path.read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001  # silent-cleanup（缺失文档返回 None）
        return None
    cache_key = (str(key), st.st_mtime_ns, st.st_size)
    if cache_key in _cache:
        body, toc, version = _cache[cache_key]
        return {"key": key, "title": title, "source": source, "version": version,
                "html": body, "toc": toc, "css": DOC_CSS}
    if path.suffix.lower() == ".md":
        body, toc = _render_markdown(raw)
        body = _strip_external_links(body)
    else:
        body = f"<pre><code>{html.escape(raw)}</code></pre>"
        toc = ""
    version = raw_version()
    _cache[cache_key] = (body, toc, version)
    return {"key": key, "title": title, "source": source, "version": version,
            "html": body, "toc": toc, "css": DOC_CSS}


def raw_version() -> str:
    try:
        import yaml
        return str(yaml.safe_load((ROOT / "metadata.yaml").read_text(encoding="utf-8")).get("version") or "")
    except Exception:  # noqa: BLE001  # silent-cleanup
        return ""
