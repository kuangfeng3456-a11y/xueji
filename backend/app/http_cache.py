"""所有已登录 GET 的华为云 DCS 缓存。

写操作（POST/PUT/PATCH/DELETE）成功后递增用户版本号，旧缓存立刻失效。
流式输出、导出和媒体不缓存。同一个缓存键同时只有一个请求回源，避免把 RDS 打满。
"""

import asyncio
from typing import Dict, Optional

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from .cache import cache
from .security import decode_token

_SKIP = ("/stream", "/export", "/media", "/upload", "/friends")
# 专注心跳和画面抽帧不改变各页读数据，不能把整站缓存打掉
_NO_BUMP = ("/presence", "/vision")
_MAX_BODY = 480_000
_GEN: Dict[int, int] = {}
_INFLIGHT: Dict[str, asyncio.Future] = {}


def _user_id(request: Request) -> Optional[int]:
    header = request.headers.get("authorization") or ""
    token = header[7:].strip() if header.lower().startswith("bearer ") else ""
    if not token:
        token = (request.headers.get("x-auth-token") or "").strip()
    if not token:
        return None
    payload = decode_token(token)
    if not payload:
        return None
    try:
        return int(payload.get("sub"))
    except (TypeError, ValueError):
        return None


def _generation(user_id: int) -> int:
    if user_id in _GEN:
        return _GEN[user_id]
    raw = cache.get_json(f"httpgen:{user_id}")
    try:
        value = int(raw or 0)
    except (TypeError, ValueError):
        value = 0
    _GEN[user_id] = value
    return value


def _bump(user_id: int) -> None:
    _GEN[user_id] = cache.incr(f"httpgen:{user_id}", ttl=7 * 86400)


def _skip(path: str) -> bool:
    return any(part in path for part in _SKIP)


def _swr_ttl(response: Response) -> tuple:
    """课表这类先返回、后台补视频的响应只短缓存，避免十分钟内一直看到空视频。"""
    try:
        soft = int(response.headers.get("x-swr-soft") or 90)
        hard = int(response.headers.get("x-swr-hard") or 600)
    except (TypeError, ValueError):
        return 90, 600
    soft = max(1, min(soft, 600))
    hard = max(soft + 1, min(hard, 3600))
    return soft, hard


class HttpGetCacheMiddleware:
    """只包 /api。页面和静态文件直接放过，避免 BaseHTTPMiddleware 把断开的请求变成 500。"""

    def __init__(self, app):
        self.app = app
        self._api = BaseHTTPMiddleware(app, dispatch=self.dispatch)

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path") or ""
        if not path.startswith("/api") or _skip(path):
            await self.app(scope, receive, send)
            return
        await self._api(scope, receive, send)

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        method = request.method.upper()
        if not path.startswith("/api") or _skip(path):
            return await call_next(request)

        uid = _user_id(request)
        if method != "GET":
            response = await call_next(request)
            if (
                uid
                and method in {"POST", "PUT", "PATCH", "DELETE"}
                and response.status_code < 400
                and not any(part in path for part in _NO_BUMP)
            ):
                await asyncio.to_thread(_bump, uid)
            return response
        if not uid:
            return await call_next(request)

        gen = await asyncio.to_thread(_generation, uid)
        key = f"http:v1:{uid}:{gen}:{path}?{request.url.query}"
        cached, _fresh = await asyncio.to_thread(cache.get_swr, key)
        if isinstance(cached, dict) and isinstance(cached.get("b"), str):
            return Response(content=cached["b"], media_type="application/json")

        waiter = _INFLIGHT.get(key)
        if waiter is not None:
            shared = await waiter
            if shared:
                return Response(content=shared, status_code=200, media_type="application/json")

        loop = asyncio.get_running_loop()
        gate: asyncio.Future = loop.create_future()
        _INFLIGHT[key] = gate
        try:
            response = await call_next(request)
            ctype = response.headers.get("content-type", "")
            if response.status_code != 200 or "json" not in ctype:
                return response
            chunks = []
            total = 0
            async for chunk in response.body_iterator:
                chunks.append(chunk)
                total += len(chunk)
            body = b"".join(chunks)
            if total <= _MAX_BODY:
                try:
                    soft, hard = _swr_ttl(response)
                    await asyncio.to_thread(
                        cache.set_swr, key, {"b": body.decode("utf-8")}, soft, hard
                    )
                except Exception:
                    pass
            gate.set_result(body)
            return Response(content=body, status_code=200, media_type="application/json")
        finally:
            if not gate.done():
                gate.set_result(b"")
            _INFLIGHT.pop(key, None)
