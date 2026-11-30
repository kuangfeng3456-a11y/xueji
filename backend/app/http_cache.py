"""所有已登录 GET 的华为云 DCS 缓存。

写操作（POST/PUT/PATCH/DELETE）成功后递增用户版本号，旧缓存立刻失效。
流式输出、导出和媒体不缓存。
"""

from typing import Dict, Optional

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from .cache import cache
from .security import decode_token

_SKIP = ("/stream", "/export", "/media", "/upload")
# 专注心跳和画面抽帧不改变各页读数据，不能把整站缓存打掉
_NO_BUMP = ("/presence", "/vision")
_MAX_BODY = 480_000
_GEN: Dict[int, int] = {}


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


class HttpGetCacheMiddleware(BaseHTTPMiddleware):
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
                _bump(uid)
            return response
        if not uid:
            return await call_next(request)

        key = f"http:v1:{uid}:{_generation(uid)}:{path}?{request.url.query}"
        cached, _fresh = cache.get_swr(key)
        if isinstance(cached, dict) and isinstance(cached.get("b"), str):
            return Response(content=cached["b"], media_type="application/json")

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
                cache.set_swr(key, {"b": body.decode("utf-8")}, soft_ttl=90, hard_ttl=600)
            except Exception:
                pass
        return Response(content=body, status_code=200, media_type="application/json")
