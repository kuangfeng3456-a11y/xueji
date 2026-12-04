"""按用户或 IP 的滑动窗口限流。窗口内计数放在缓存里，过期自动清零。"""

from fastapi import HTTPException

from ..cache import cache


def limit_user(user_id: int, bucket: str, limit: int = 30, window: int = 60) -> None:
    count = cache.incr(f"ratelimit:{bucket}:{user_id}", ttl=window)
    if count > limit:
        raise HTTPException(status_code=429, detail="操作过于频繁，请稍后再试")
