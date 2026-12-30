"""SSRF-safe URL checks (standard library only)."""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlparse


def _is_public_ip(ip) -> bool:
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_reserved or ip.is_unspecified)


def is_safe_url(url: str, *, allow_http: bool = False) -> bool:
    try:
        u = urlparse(str(url or "").strip())
        if u.scheme not in ({"http", "https"} if allow_http else {"https"}):
            return False
        if u.username or u.password:
            return False
        host = (u.hostname or "").strip().lower()
        if not host or host == "localhost":
            return False
        try:
            return _is_public_ip(ipaddress.ip_address(host))
        except ValueError:
            return True
    except Exception:
        return False


def _resolve_public(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if not _is_public_ip(ip):
                return False
        return True
    except Exception:
        return True  # actual fetch fails; don't reject offline environments


async def is_safe_url_async(url: str, *, allow_http: bool = False) -> bool:
    if not is_safe_url(url, allow_http=allow_http):
        return False
    host = (urlparse(str(url)).hostname or "").strip().lower()
    try:
        ipaddress.ip_address(host); return True
    except ValueError:
        return await asyncio.to_thread(_resolve_public, host)
