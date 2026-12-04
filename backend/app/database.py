import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

logger = logging.getLogger("xueji.database")
LOCAL_SQLITE = Path(__file__).resolve().parent.parent / "xueji.db"
FALLBACK_URL_PREFIX = "sqlite:///"
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


def fallback_allowed() -> bool:
    """生产环境默认禁止回退本地 SQLite。演示和开发保持自动回退。"""
    raw = os.getenv("ALLOW_SQLITE_FALLBACK", "").strip().lower()
    if raw in _TRUE:
        return True
    if raw in _FALSE:
        return False
    return os.getenv("APP_ENV", "").strip().lower() not in {"production", "prod"}


def _create_engine(url: str):
    if url.startswith("sqlite"):
        # busy timeout：写锁等待上限，避免并发写入时长时间卡住
        return create_engine(
            url, connect_args={"check_same_thread": False, "timeout": 10}
        )
    # connect_timeout 取 10 秒：公网访问华为云 RDS 时握手偶发超过 3 秒，
    # 过短会导致已恢复的实例被误判不可达并回退 SQLite。
    connect_args = {"connect_timeout": 10}
    if settings.RDS_SSL_CA:
        connect_args["ssl"] = {"ca": settings.RDS_SSL_CA}
    return create_engine(
        url,
        connect_args=connect_args,
        pool_pre_ping=True,
        # 公网 RDS + 并行回源时连接要够用，否则页面会在连接池里空等
        pool_size=20,
        max_overflow=40,
        pool_recycle=1800,
        pool_timeout=30,
    )


def _probe_database(target: Engine) -> str:
    """探测数据库可用性，成功返回空串，失败返回截断后的错误信息。"""
    try:
        with target.connect() as connection:
            connection.execute(text("SELECT 1"))
        return ""
    except Exception as exc:  # pragma: no cover - 具体异常类型依赖驱动
        return str(exc)[:200]


@dataclass(frozen=True)
class DatabaseRuntime:
    """启动时确定的数据库运行状态，便于测试与健康检查复用。"""

    url: str
    backend: str
    fallback: bool
    error: str
    engine: Engine


def resolve_database(
    primary_url: str,
    *,
    engine_factory: Callable[[str], Engine] = _create_engine,
    probe: Callable[[Engine], str] = _probe_database,
    local_sqlite: Path = LOCAL_SQLITE,
    allow_fallback: bool = True,
    probe_attempts: int = 1,
    pause: Callable[[float], None] = time.sleep,
) -> DatabaseRuntime:
    """解析数据库后端。

    演示环境在 RDS 探活失败时回退本地 SQLite。生产环境
    （``ALLOW_SQLITE_FALLBACK=false`` 或 ``APP_ENV=production``）探活失败则拒绝启动，
    避免写入落到本机文件。短暂断连会先重试，再做这个决定。
    """
    backend = "rds" if "mysql" in primary_url else "sqlite"
    active_engine = engine_factory(primary_url)

    if backend != "rds":
        return DatabaseRuntime(primary_url, backend, False, "", active_engine)

    attempts = max(1, probe_attempts)
    error = ""
    for attempt in range(attempts):
        error = probe(active_engine)
        if not error:
            return DatabaseRuntime(primary_url, backend, False, "", active_engine)
        if attempt + 1 < attempts:
            logger.warning("RDS 探活失败，准备重试（%s/%s）：%s", attempt + 1, attempts, error)
            pause(0.5)

    active_engine.dispose()
    if not allow_fallback:
        raise RuntimeError(
            "RDS 不可达，生产环境已禁止回退本地 SQLite。"
            "请恢复数据库连接，或在演示环境设置 ALLOW_SQLITE_FALLBACK=true。"
            f" 原因：{error}"
        )

    fallback_url = f"{FALLBACK_URL_PREFIX}{local_sqlite.as_posix()}"
    fallback_engine = engine_factory(fallback_url)
    return DatabaseRuntime(fallback_url, "sqlite-fallback", True, error, fallback_engine)


PRIMARY_DATABASE_URL = settings.DATABASE_URL
_runtime = resolve_database(
    PRIMARY_DATABASE_URL,
    allow_fallback=fallback_allowed(),
    probe_attempts=2 if "mysql" in PRIMARY_DATABASE_URL else 1,
)
ACTIVE_DATABASE_URL = _runtime.url
ACTIVE_DATABASE_BACKEND = _runtime.backend
DATABASE_FALLBACK = _runtime.fallback
DATABASE_ERROR = _runtime.error

engine = _runtime.engine

if ACTIVE_DATABASE_BACKEND == "rds":
    logger.info("云数据库 RDS 连接正常")
elif DATABASE_FALLBACK:
    logger.warning("RDS 不可达，已自动回退本地 SQLite：%s", DATABASE_ERROR)
else:
    logger.info("使用本地 SQLite 数据库：%s", ACTIVE_DATABASE_URL)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()