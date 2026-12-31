"""Minimal QQ official REST client (AstrBot bundled httpx)."""
from __future__ import annotations

import asyncio
import time
from typing import Any
from urllib.parse import quote

try:
    import httpx
except Exception:  # pragma: no cover
    httpx = None


class QQAPIError(RuntimeError):
    """类 QQAPIError：qq_api 模块的数据/业务对象。"""
    def __init__(self, code: int | str, message: str, *, retryable: bool = False):
        super().__init__(str(message))
        self.code = code
        self.message = str(message)
        self.retryable = retryable


def _raw_group(value: str) -> str:
    text = str(value or "")
    return text.split("::", 1)[1] if "::" in text else text


def _seg(value: str) -> str:
    return quote(str(value or ""), safe="")


class QQOpenAPIClient:
    """类 QQOpenAPIClient：qq_api 模块的数据/业务对象。"""
    API_BASE = "https://api.sgroup.qq.com"
    TOKEN_URL = "https://bots.qq.com/app/getAppAccessToken"

    def __init__(self, appid: str, secret: str, *, timeout: float = 10.0):
        if httpx is None:
            raise RuntimeError("httpx is unavailable in AstrBot environment")
        self.appid = str(appid)
        self.secret = str(secret)
        self.timeout = timeout
        self._token = ""
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    async def _get_token(self) -> str:
        if self._token and time.time() < self._expires_at - 60:
            return self._token
        async with self._lock:
            if self._token and time.time() < self._expires_at - 60:
                return self._token
            try:
                async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=False) as cli:
                    r = await cli.post(self.TOKEN_URL, json={"appId": self.appid, "clientSecret": self.secret})
                data = r.json()
                if r.status_code >= 400 or not data.get("access_token"):
                    raise QQAPIError(data.get("code", r.status_code), data.get("message", "token request failed"))
                self._token = str(data["access_token"])
                self._expires_at = time.time() + int(data.get("expires_in") or 7200)
                return self._token
            except QQAPIError:
                raise
            except Exception as exc:
                raise QQAPIError("TOKEN_ERROR", type(exc).__name__, retryable=True) from exc

    async def request(self, method: str, path: str, *, json_body: dict | None = None,
                      params: dict | None = None) -> dict[str, Any]:
        token = await self._get_token()
        url = self.API_BASE + path
        headers = {"Authorization": f"QQBot {token}"}
        try:
            async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=False) as cli:
                r = await cli.request(method, url, headers=headers, json=json_body, params=params)
            try:
                data = r.json()
            except Exception:
                data = {}
            if r.status_code >= 400:
                code = data.get("code", r.status_code)
                msg = data.get("message") or f"HTTP {r.status_code}"
                raise QQAPIError(code, msg, retryable=r.status_code >= 500)
            return data if isinstance(data, dict) else {"data": data}
        except QQAPIError:
            raise
        except Exception as exc:
            raise QQAPIError("REQUEST_ERROR", type(exc).__name__, retryable=True) from exc

    async def get_join_requests(self, group_openid: str, *, cursor: str = "", limit: int = 20) -> dict:
        return await self.request("GET", f"/v2/groups/{_seg(_raw_group(group_openid))}/join_request_list",
                                  params={"cursor": cursor, "limit": max(1, min(int(limit), 50))})

    async def approval_join_request(self, group_openid: str, member_openid: str, *, approve: bool,
                                    reject_reason: str = "", join_request_id: str = "") -> dict:
        body: dict[str, Any] = {"op": "approve" if approve else "decline"}
        if join_request_id:
            body["join_request_id"] = str(join_request_id)
        if not approve and reject_reason:
            body["reject_reason"] = reject_reason[:120]
        return await self.request("POST", f"/v2/groups/{_seg(_raw_group(group_openid))}/approval_join_request/{_seg(member_openid)}",
                                  json_body=body)

    async def restrict_chat_setting(self, group_openid: str, member_openid: str, *,
                                    op: str = "add", mute_expire_at: str = "") -> dict:
        members = [{"op": op, "member_openid": member_openid}]
        if op == "add":
            members[0]["mute_expire_at"] = mute_expire_at
        return await self.request("POST", f"/v2/groups/{_seg(_raw_group(group_openid))}/restrict_chat_setting",
                                  json_body={"members": members})

    async def delete_message(self, group_openid: str, message_id: str) -> dict:
        return await self.request("DELETE", f"/v2/groups/{_seg(_raw_group(group_openid))}/messages/{_seg(message_id)}")

    async def batch_remove_members(self, group_openid: str, member_openids: list[str]) -> dict:
        ids = [str(x) for x in member_openids if str(x)][:20]
        return await self.request("POST", f"/v2/groups/{_seg(_raw_group(group_openid))}/batch_remove_members",
                                  json_body={"member_openids": ids})

    async def list_join_approval_strategies(self) -> dict:
        return await self.request("GET", "/v2/groups/join_approval_strategy")

    async def create_join_approval_strategy(self, body: dict) -> dict:
        return await self.request("POST", "/v2/groups/join_approval_strategy", json_body=body)

    async def update_join_approval_strategy(self, strategy_id: str, body: dict) -> dict:
        return await self.request("PATCH", f"/v2/groups/join_approval_strategy/{_seg(strategy_id)}", json_body=body)

    async def delete_join_approval_strategy(self, strategy_id: str) -> dict:
        return await self.request("DELETE", f"/v2/groups/join_approval_strategy/{_seg(strategy_id)}")

    async def execute_join_approval_strategy(self, strategy_id: str) -> dict:
        return await self.request("POST", f"/v2/groups/join_approval_strategy/{_seg(strategy_id)}/execute")

    async def update_join_approval_whitelist(self, strategy_id: str, body: dict) -> dict:
        return await self.request("POST", f"/v2/groups/join_approval_strategy/{_seg(strategy_id)}/whitelist_users",
                                  json_body=body)

    async def get_group_info(self, group_openid: str) -> dict:
        return await self.request("GET", f"/v2/groups/{_seg(_raw_group(group_openid))}/info")

    async def get_bot_state(self, group_openid: str) -> dict:
        return await self.request("GET", f"/v2/groups/{_seg(_raw_group(group_openid))}/bot_state")

    async def send_group_message(self, group_openid: str, content: str, *, msg_id: str = "",
                                 event_id: str = "", msg_seq: int | None = None,
                                 markdown: bool = False, keyboard: dict | None = None) -> dict:
        seq = int(msg_seq) if msg_seq is not None else (getattr(self, "_send_seq", 0) % 100000) + 1
        self._send_seq = seq
        body = {"msg_type": 2 if markdown else 0, "msg_seq": max(1, min(seq, 100000))}
        if markdown: body["markdown"] = {"content": str(content or "")[:4000]}
        else: body["content"] = str(content or "")[:4000]
        if keyboard: body["keyboard"] = keyboard
        if event_id: body["event_id"] = event_id
        elif msg_id: body["msg_id"] = msg_id
        return await self.request("POST", f"/v2/groups/{_seg(_raw_group(group_openid))}/messages", json_body=body)

    async def upload_group_file(self, group_openid: str, *, file_type: int = 1,
                                file_data: str = "", url: str = "", file_name: str = "") -> dict:
        """Upload a rich-media file (1=image 2=video 3=voice) to a group."""
        body: dict[str, Any] = {"file_type": int(file_type)}
        if url:
            body["url"] = str(url)[:1000]
        if file_data:
            body["file_data"] = str(file_data)
        if file_name:
            body["file_name"] = str(file_name)[:120]
        return await self.request("POST", f"/v2/groups/{_seg(_raw_group(group_openid))}/files", json_body=body)

    async def send_group_media(self, group_openid: str, file_info: str, *, content: str = "",
                               msg_id: str = "", event_id: str = "", msg_seq: int | None = None) -> dict:
        seq = int(msg_seq) if msg_seq is not None else (getattr(self, "_send_seq", 0) % 100000) + 1
        self._send_seq = seq
        body: dict[str, Any] = {"msg_type": 7, "msg_seq": max(1, min(seq, 100000)),
                                "media": {"file_info": str(file_info)}}
        if content:
            body["content"] = str(content)[:4000]
        if event_id:
            body["event_id"] = event_id
        elif msg_id:
            body["msg_id"] = msg_id
        return await self.request("POST", f"/v2/groups/{_seg(_raw_group(group_openid))}/messages", json_body=body)

    async def get_bot_info(self) -> dict:
        return await self.request("GET", "/users/@me")

    async def get_group_member(self, group_openid: str, member_openid: str) -> dict:
        return await self.request("GET", f"/v2/groups/{_seg(_raw_group(group_openid))}/members/{_seg(member_openid)}")

    async def list_group_members(self, group_openid: str, max_pages: int = 20) -> list[dict]:
        out = []; cursor = ""
        for _ in range(max(1, int(max_pages))):
            params = {"cursor": cursor} if cursor else None
            data = await self.request("GET", f"/v2/groups/{_seg(_raw_group(group_openid))}/members", params=params)
            rows = data.get("members") or data.get("list") or []
            out.extend([r for r in rows if isinstance(r, dict)])
            cursor = str(data.get("next_cursor") or "")
            if not cursor or not rows: break
        return out
