import asyncio
import logging
import os
import re
import sys
import time
import uuid
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware

from .http_cache import HttpGetCacheMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from .api import (
    advanced,
    ai_lab,
    auth,
    admin,
    cloud_services,
    commitment,
    vocab,
    practice,
    teaching,
    exam_prep,
    media_proxy,
    coach,
    cockpit,
    dashboard,
    entertainment,
    eval_center,
    family,
    evidence,
    experiments,
    focus,
    goals,
    insights,
    integrations,
    knowledge,
    knowledge_base,
    knowledge_graph,
    learning,
    learning_events,
    lsv,
    model_gateway,
    module_ai,
    plan,
    prompt_center,
    psychology,
    rag,
    risks,
    risk_forecast,
    schedule,
    simulation,
    skill_market,
    social,
    stream,
    study_tools,
    tutor,
    teacher,
    campus,
)
from .cache import cache
from .config import settings
from .database import (
    ACTIVE_DATABASE_BACKEND,
    ACTIVE_DATABASE_URL,
    DATABASE_ERROR,
    DATABASE_FALLBACK,
    Base,
    SessionLocal,
    engine,
)
from .llm import llm
from .prompts.registry import sync_prompt_versions

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

FRONTEND_DIST = Path(settings.FRONTEND_DIST)
UPLOAD_DIR = Path(settings.UPLOAD_DIR)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
logger = logging.getLogger("xueji")
if not logger.handlers:
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    _worker = os.environ.get("XUEJI_TEST_WORKER") or os.environ.get("PYTEST_XDIST_WORKER", "")
    _log_name = f"app-{_worker}.log" if _worker else "app.log"
    file_handler = RotatingFileHandler(
        LOG_DIR / _log_name, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    logger.propagate = False


def ensure_schema() -> None:
    """建表并为旧数据库补充新增列，SQLite 与 MySQL 通用。"""
    Base.metadata.create_all(bind=engine)

    def _table_columns(connection, table: str) -> set:
        # 不用 Inspector 缓存：全量测试里刚 DROP/重建后，反射结果会串台
        dialect = connection.dialect.name
        if dialect == "sqlite":
            rows = connection.execute(text(f"PRAGMA table_info('{table}')")).fetchall()
            return {row[1] for row in rows}
        rows = connection.execute(
            text(
                "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table"
            ),
            {"table": table},
        ).fetchall()
        return {row[0] for row in rows}

    def _table_names(connection) -> set:
        dialect = connection.dialect.name
        if dialect == "sqlite":
            rows = connection.execute(
                text("SELECT name FROM sqlite_master WHERE type='table'")
            ).fetchall()
            return {row[0] for row in rows}
        rows = connection.execute(text("SHOW TABLES")).fetchall()
        return {row[0] for row in rows}

    def add_columns(table: str, columns: dict) -> None:
        with engine.begin() as connection:
            if table not in _table_names(connection):
                return
            existing = _table_columns(connection, table)
            for name, ddl in columns.items():
                if name in existing:
                    continue
                try:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
                    existing.add(name)
                except Exception as exc:
                    message = str(exc).lower()
                    if "duplicate column" in message or "already exists" in message:
                        existing.add(name)
                        continue
                    raise

    add_columns(
        "mistakes",
        {
            "image_url": "VARCHAR(255)",
            "distractor_cause": "VARCHAR(32)",
        },
    )
    add_columns(
        "goals",
        {
            "force_mode": "BOOLEAN DEFAULT 0",
            "min_daily_minutes": "INTEGER DEFAULT 30",
            "camera_required": "BOOLEAN DEFAULT 0",
        },
    )
    add_columns(
        "users",
        {
            # 平台超级管理员（开发者账号）：老库补列，默认 False
            "is_superadmin": "BOOLEAN DEFAULT 0",
            "role": "VARCHAR(16) DEFAULT 'student'",
        },
    )
    add_columns(
        "classes",
        {"external_ref": "VARCHAR(64)"},
    )
    add_columns(
        "skill_packages",
        {
            "status": "VARCHAR(16) DEFAULT 'approved'",
            "author_id": "INTEGER",
            "reviewer_id": "INTEGER",
            "review_note": "VARCHAR(255) DEFAULT ''",
            "shared": "BOOLEAN DEFAULT 1",
            "share_code": "VARCHAR(16)",
        },
    )
    add_columns(
        "coach_sessions",
        {"closing": "TEXT"},
    )
    add_columns(
        "tasks",
        {
            "skip_reason": "VARCHAR(255)",
            "feedback": "VARCHAR(16)",
        },
    )


def _reject_default_secret() -> None:
    """生产环境禁止带着仓库里的默认签名密钥启动。"""
    from .config import settings

    app_env = os.getenv("APP_ENV", "").lower()
    if os.getenv("XUEJI_TESTING") == "1" or app_env not in ("production", "prod"):
        return
    if settings.SECRET_KEY in ("", "xueji-dev-secret-please-change"):
        raise RuntimeError("生产环境必须通过环境变量 SECRET_KEY 设置随机长串")


@asynccontextmanager
async def lifespan(app: FastAPI):
    _reject_default_secret()
    ensure_schema()
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with SessionLocal() as db:
            sync_prompt_versions(db)
            from .services.eval_cases import seed_eval_cases

            seed_eval_cases(db)
    except Exception:  # noqa: BLE001 - 提示词/用例初始化失败不阻断启动
        logger.warning("提示词版本或用例同步失败，已跳过", exc_info=True)
    logger.info(
        "启动完成 | database=%s fallback=%s cache=%s llm=%s",
        ACTIVE_DATABASE_BACKEND,
        DATABASE_FALLBACK,
        cache.backend,
        llm.available,
    )
    if DATABASE_FALLBACK:
        logger.warning("云数据库降级运行：%s", DATABASE_ERROR)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    description="以学习状态数据为核心的自适应 AI 学习教练：生成、执行、反馈、重排的闭环。",
    lifespan=lifespan,
)

# 加在 GZip 内侧，缓存的是未压缩 JSON；写请求在这里递增版本号
app.add_middleware(HttpGetCacheMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=800)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AccessLogMiddleware:
    """纯 ASGI 访问日志和缓存头。不用 BaseHTTPMiddleware，避免页面请求被记成「没有响应」。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        request_id = ""
        for key, value in scope.get("headers") or []:
            if key.lower() == b"x-request-id" and value:
                request_id = value.decode("latin1")
                break
        if not request_id:
            request_id = uuid.uuid4().hex[:12]
        path = scope.get("path") or ""
        method = scope.get("method") or ""
        scope.setdefault("state", {})["request_id"] = request_id
        status = {"code": 500}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                headers = list(message.get("headers") or [])
                suffix = path.rsplit("/", 1)[-1]
                hashed_asset = bool(re.search(r"-[A-Za-z0-9_]{6,}\.(js|css)$", suffix))
                if hashed_asset:
                    cache_value = b"public, max-age=31536000, immutable"
                else:
                    cache_value = b"no-store"
                headers.append((b"cache-control", cache_value))
                headers.append((b"x-request-id", request_id.encode("latin1")))
                headers.append((b"x-trace-id", request_id.encode("latin1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            logger.exception("请求异常 %s %s request_id=%s", method, path, request_id)
            raise
        finally:
            latency = round((time.perf_counter() - started) * 1000, 1)
            logger.info(
                "%s %s -> %s %sms trace_id=%s",
                method,
                path,
                status["code"],
                latency,
                request_id,
            )


app.add_middleware(AccessLogMiddleware)


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "") or "unknown"


@app.exception_handler(SQLAlchemyError)
async def database_exception_handler(request: Request, exc: SQLAlchemyError):
    logger.exception("数据库异常 %s %s request_id=%s", request.method, request.url.path, _request_id(request))
    return JSONResponse(
        status_code=503,
        content={"detail": "数据库暂不可用，请检查云数据库状态或稍后重试", "request_id": _request_id(request)},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("未处理异常 %s %s request_id=%s", request.method, request.url.path, _request_id(request))
    return JSONResponse(
        status_code=500,
        content={"detail": "服务内部错误，已记录日志", "request_id": _request_id(request)},
    )

for module in (
    auth,
    goals,
    commitment,
    plan,
    psychology,
    learning,
    learning_events,
    lsv,
    module_ai,
    model_gateway,
    dashboard,
    admin,
    entertainment,
    eval_center,
    family,
    social,
    coach,
    skill_market,
    focus,
    insights,
    study_tools,
    tutor,
    teacher,
    integrations,
    cockpit,
    knowledge,
    knowledge_base,
    knowledge_graph,
    simulation,
    prompt_center,
    stream,
    risks,
    schedule,
    rag,
    experiments,
    ai_lab,
    advanced,
    evidence,
    risk_forecast,
    cloud_services,
    vocab,
    practice,
    teaching,
    exam_prep,
    media_proxy,
    campus,
):
    app.include_router(module.router, prefix=settings.API_PREFIX)



def _public_database_error(raw: str) -> str:
    """对外返回脱敏后的数据库错误，避免 /api/health 泄露 RDS 主机地址。"""
    if not raw:
        return ""
    text = str(raw).replace("\n", " ")
    text = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", "[redacted-host]", text)
    text = re.sub(r"on '([^']+)'", "on '[redacted-host]'", text)
    return text[:120]


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "degraded" if DATABASE_FALLBACK else "ok",
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "database": ACTIVE_DATABASE_BACKEND,
        "database_fallback": DATABASE_FALLBACK,
        "database_error": _public_database_error(DATABASE_ERROR),
        "cache": cache.backend,
        "llm": llm.available,
    }


if UPLOAD_DIR.exists():
    app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")
else:
    app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR), check_dir=False), name="uploads")

if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="web")
