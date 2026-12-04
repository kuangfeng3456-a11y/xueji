import json
import random
import threading
import time
from typing import Any, Optional, Tuple

from .config import settings


class MemoryCache:
    def __init__(self) -> None:
        self._data: dict[str, tuple[float, str]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[str]:
        with self._lock:
            item = self._data.get(key)
            if not item:
                return None
            expire_at, value = item
            if expire_at and expire_at < time.time():
                self._data.pop(key, None)
                return None
            return value

    def set(self, key: str, value: str, ttl: int = 300) -> None:
        with self._lock:
            self._data[key] = (time.time() + ttl if ttl else 0, value)

    def delete(self, key: str) -> None:
        with self._lock:
            self._data.pop(key, None)

    def incr(self, key: str, ttl: int = 60) -> int:
        with self._lock:
            item = self._data.get(key)
            now = time.time()
            if not item or (item[0] and item[0] < now):
                # 计数窗口已过期，重新从 1 开始，避免限流永久生效
                count, expire_at = 1, now + ttl
            else:
                expire_at, value = item
                count = int(value) + 1
            self._data[key] = (expire_at, str(count))
            return count


class Cache:
    def __init__(self) -> None:
        self._fallback = MemoryCache()
        self._redis = None
        self._redis_next_try = 0.0
        self._connect_redis()

    def _connect_redis(self) -> None:
        """公网 DCS 首包经常超过 1 秒，连不上就隔一会儿再试，避免永久退回内存。"""
        if self._redis is not None or not settings.REDIS_URL:
            return
        if time.time() < self._redis_next_try:
            return
        try:
            import redis

            ssl_options = {}
            if settings.REDIS_SSL_CA:
                ssl_options["ssl_ca_certs"] = settings.REDIS_SSL_CA
            client = redis.Redis.from_url(
                settings.REDIS_URL,
                decode_responses=True,
                socket_connect_timeout=8,
                socket_timeout=5,
                health_check_interval=30,
                **ssl_options,
            )
            client.ping()
            self._redis = client
        except Exception:
            self._redis = None
            self._redis_next_try = time.time() + 20

    @property
    def backend(self) -> str:
        return "redis" if self._redis is not None else "memory"

    def ping(self) -> bool:
        if self._redis is None:
            return True
        try:
            return bool(self._redis.ping())
        except Exception:
            return False

    def info(self) -> dict:
        if self._redis is None:
            return {"backend": "memory"}
        try:
            raw = self._redis.info()
            return {
                "backend": "redis",
                "version": raw.get("redis_version", ""),
                "used_memory_human": raw.get("used_memory_human", ""),
                "connected_clients": raw.get("connected_clients", 0),
            }
        except Exception:
            return {"backend": "redis", "version": "", "used_memory_human": "", "connected_clients": 0}

    def get_json(self, key: str) -> Optional[Any]:
        # 本进程内存优先。公网 DCS 往返常常超过 1 秒，不能挡在首屏前面。
        if self._redis is None:
            self._connect_redis()
        raw = self._fallback.get(key)
        if raw is None and self._redis is not None:
            try:
                raw = self._redis.get(key)
            except Exception:
                raw = None
            if raw is not None:
                self._fallback.set(key, raw, ttl=600)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except Exception:
            return None

    def set_json(self, key: str, value: Any, ttl: int = 300) -> None:
        if self._redis is None:
            self._connect_redis()
        raw = json.dumps(value, ensure_ascii=False, default=str)
        # 本机 L1 与 DCS 同步 TTL，避免 45s 级短缓存反复打公网 RDS
        self._fallback.set(key, raw, ttl)
        if self._redis is None:
            return
        client = self._redis

        def _write() -> None:
            try:
                client.setex(key, ttl, raw)
            except Exception:
                pass

        threading.Thread(target=_write, daemon=True).start()

    def get_swr(self, key: str) -> Tuple[Optional[Any], bool]:
        """华为云 DCS Cache-Aside + SWR：返回 (value, is_fresh)。

        信封 {"v": payload, "fresh_until": unix}；硬 TTL 更长，软过期后仍可立刻返回旧值。
        """
        entry = self.get_json(key)
        if entry is None:
            return None, False
        if isinstance(entry, dict) and "v" in entry and "fresh_until" in entry:
            try:
                fresh = time.time() < float(entry["fresh_until"])
            except (TypeError, ValueError):
                fresh = False
            return entry.get("v"), fresh
        # 兼容旧版纯 payload
        return entry, True

    def set_swr(
        self,
        key: str,
        value: Any,
        soft_ttl: int = 90,
        hard_ttl: int = 600,
    ) -> None:
        """写入 SWR 信封；TTL 加抖动，降低华为云社区提到的缓存雪崩。"""
        soft = max(15, soft_ttl + random.randint(0, 20))
        hard = max(soft + 30, hard_ttl + random.randint(0, 60))
        envelope = {"v": value, "fresh_until": time.time() + soft}
        self.set_json(key, envelope, ttl=hard)

    def try_lock(self, key: str, ttl: int = 15) -> bool:
        """单飞锁：软过期后台回源时只放一个重建，防击穿 RDS。"""
        lock_key = f"lock:{key}"
        if self._redis is not None:
            try:
                return bool(self._redis.set(lock_key, "1", nx=True, ex=ttl))
            except Exception:
                pass
        # 内存兜底
        if self._fallback.get(lock_key) is not None:
            return False
        self._fallback.set(lock_key, "1", ttl=ttl)
        return True

    def delete(self, key: str) -> None:
        if self._redis is not None:
            try:
                self._redis.delete(key)
            except Exception:
                pass
        self._fallback.delete(key)

    def incr(self, key: str, ttl: int = 60) -> int:
        if self._redis is not None:
            try:
                count = int(self._redis.incr(key))
                if count == 1:
                    self._redis.expire(key, ttl)
                return count
            except Exception:
                pass
        return self._fallback.incr(key, ttl)

    def dashboard_version(self, user_id: int) -> int:
        value = self.get_json(f"dash_ver:{user_id}")
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    def invalidate_dashboard(self, user_id: int, goal_id: Optional[int] = None) -> None:
        # 版本号递增即可让 dashboard:v4:…:ver 全部失效；不必精确删旧 key
        self.incr(f"dash_ver:{user_id}", ttl=86400)
        if goal_id is not None:
            self.delete(f"dashboard:{user_id}:{goal_id}")


cache = Cache()