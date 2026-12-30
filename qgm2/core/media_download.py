"""Safe standard-library media downloader."""
from __future__ import annotations

import asyncio
import http.client
import ssl
from urllib.parse import urlparse

from .netguard import is_safe_url_async


async def download_media(url: str, *, max_bytes: int = 20 * 1024 * 1024,
                         timeout: float = 10.0, allow_http: bool = False) -> tuple[bytes, str]:
    if max_bytes <= 0 or max_bytes > 100 * 1024 * 1024:
        raise ValueError("invalid max_bytes")
    if not await is_safe_url_async(url, allow_http=allow_http):
        raise ValueError("unsafe media url")
    from urllib.parse import urljoin
    def _fetch_once(cur_url):
        u = urlparse(cur_url)
        path = (u.path or "/") + (("?" + u.query) if u.query else "")
        if u.scheme == "https":
            conn = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=timeout, context=ssl.create_default_context())
        else:
            conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=timeout)
        try:
            conn.request("GET", path, headers={"User-Agent": "Mozilla/5.0 (compatible; AstrBot-QGM2)", "Accept": "*/*"})
            resp = conn.getresponse()
            if resp.status in (301, 302, 303, 307, 308):
                return resp.status, str(resp.getheader("Location") or ""), None, ""
            if resp.status < 200 or resp.status >= 300:
                raise ValueError(f"http status {resp.status}")
            mime = str(resp.getheader("Content-Type") or "").split(";")[0].strip().lower()
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise ValueError("media too large")
            return resp.status, "", data, mime
        finally:
            conn.close()
    async def _fetch():
        cur = url; last_status = 0
        for _hop in range(4):
            if not await is_safe_url_async(cur, allow_http=allow_http):
                raise ValueError("unsafe media url")
            status, location, data, mime = await asyncio.to_thread(_fetch_once, cur)
            if status in (301, 302, 303, 307, 308):
                if not location or _hop >= 3: raise ValueError("too many redirects")
                cur = urljoin(cur, location); last_status = status; continue
            return data, mime
        raise ValueError(f"too many redirects ({last_status})")
    return await _fetch()
