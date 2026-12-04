import asyncio
import os
import sys
from datetime import date, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

TMP_DIR = BASE_DIR / ".pytest-tmp"
TMP_DIR.mkdir(exist_ok=True)
DB_FILE = TMP_DIR / "test.db"
CLOUD_TEST = os.getenv("XUEJI_CLOUD_TEST") == "1"


def _fork_worker_database(url: str, worker: str) -> str:
    """为并行进程创建独立库，返回带新库名的连接串。"""
    import re

    import pymysql
    from sqlalchemy.engine.url import make_url

    import app.config as app_config

    parsed = make_url(url)
    worker_name = f"{parsed.database}_{worker}"
    if not re.fullmatch(r"[A-Za-z0-9_]+", worker_name):
        raise RuntimeError(f"非法的测试库名: {worker_name}")
    kwargs = {
        "host": parsed.host,
        "port": parsed.port or 3306,
        "user": parsed.username,
        "password": parsed.password or "",
        "database": parsed.database,
        "charset": "utf8mb4",
        "autocommit": True,
        "connect_timeout": 10,
    }
    if app_config.settings.RDS_SSL_CA:
        kwargs["ssl"] = {"ca": app_config.settings.RDS_SSL_CA}
    connection = pymysql.connect(**kwargs)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{worker_name}` CHARACTER SET utf8mb4"
            )
    finally:
        connection.close()
    return parsed.set(database=worker_name).render_as_string(hide_password=False)

# 默认测试必须隔离外部云服务。只有显式 XUEJI_CLOUD_TEST=1 才连华为云 RDS，
# 用来确认同一套用例在 MySQL 上也能通过。
if not CLOUD_TEST:
    for _cloud_key in (
        "RDS_HOST",
        "HUAWEI_RDS_HOST",
        "RDS_INTRANET_HOST",
        "RDS_PORT",
        "RDS_USER",
        "RDS_PASSWORD",
        "RDS_DATABASE",
        "RDS_SSL_CA",
        "REDIS_HOST",
        "DCS_HOST",
        "REDIS_PORT",
        "REDIS_PASSWORD",
        "DCS_PASSWORD",
        "REDIS_SSL_CA",
    ):
        os.environ[_cloud_key] = ""
    os.environ["DATABASE_URL"] = f"sqlite:///{DB_FILE.as_posix()}"
    os.environ["REDIS_URL"] = ""
else:
    os.environ["LLM_BASE_URL"] = ""
    os.environ["LLM_API_KEY"] = ""
    for _redis_key in (
        "REDIS_HOST",
        "REDIS_INTRANET_HOST",
        "DCS_HOST",
        "REDIS_PORT",
        "REDIS_PASSWORD",
        "DCS_PASSWORD",
        "REDIS_SSL_CA",
        "REDIS_URL",
    ):
        os.environ[_redis_key] = ""
    import app.config as app_config

    app_config._load_env_files()
    cloud_url = app_config._build_database_url()
    # 并行全量时每个进程用自己的库，避免互相 TRUNCATE。
    _worker = os.environ.get("XUEJI_TEST_WORKER") or os.environ.get("PYTEST_XDIST_WORKER", "")
    if _worker:
        cloud_url = _fork_worker_database(cloud_url, _worker)
        app_config.settings.UPLOAD_DIR = str(TMP_DIR / "uploads" / _worker)
    os.environ["DATABASE_URL"] = cloud_url
    app_config.settings.DATABASE_URL = cloud_url
    if not cloud_url.startswith("mysql"):
        raise RuntimeError("XUEJI_CLOUD_TEST=1 但没有拼出 MySQL 连接")

os.environ["XUEJI_TESTING"] = "1"
os.environ["LLM_BASE_URL"] = ""
os.environ["LLM_API_KEY"] = ""
# 自建题库（tikuAdapter）默认不在单测里连接：需要它的用例自己 monkeypatch 打开
os.environ["TIKU_ADAPTER_URL"] = ""
os.environ["FRONTEND_DIST"] = str(BASE_DIR.parent / "frontend" / "dist")

import httpx  # noqa: E402
import pytest  # noqa: E402

from app.cache import cache  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Goal, KnowledgePoint, User  # noqa: E402
from app.security import hash_password  # noqa: E402

# 本地 SQLite：schema 只在会话开始时建一次，用例之间只清数据，
# 不再每例 dispose / 删文件 / 重建 59 张表 DDL（那是全量跑变慢的主因，
# 且反复 drop/create 中途出错会留下残缺空库，连环报 no such table）。
if not CLOUD_TEST:
    Base.metadata.create_all(bind=engine)


def _wipe_sqlite_data() -> None:
    """按外键逆序清空所有表数据，保留 schema 与索引。"""
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())


@pytest.fixture(autouse=True)
def fresh_database():
    """每个用例使用全新的库表与空缓存，保证互不影响。"""
    if CLOUD_TEST:
        _reset_cloud_tables()
        cache._fallback._data.clear()
        yield
        return
    _wipe_sqlite_data()
    cache._fallback._data.clear()
    yield


_cloud_schema_ready = False
_truncate_conn = None


def _close_truncate_conn():
    global _truncate_conn
    conn = _truncate_conn
    _truncate_conn = None
    if conn is None:
        return
    try:
        conn.close()
    except Exception:  # noqa: BLE001 - 连接已断时关闭失败可以忽略
        pass


def _get_truncate_conn():
    """复用一条允许多语句的连接，避免每张表一次公网往返。"""
    global _truncate_conn
    if _truncate_conn is not None:
        return _truncate_conn
    import pymysql
    from pymysql.constants import CLIENT

    from app.config import settings

    url = engine.url
    kwargs = {
        "host": url.host,
        "port": url.port or 3306,
        "user": url.username,
        "password": url.password or "",
        "database": url.database,
        "charset": "utf8mb4",
        "autocommit": True,
        "connect_timeout": 10,
        "client_flag": CLIENT.MULTI_STATEMENTS,
    }
    if settings.RDS_SSL_CA:
        kwargs["ssl"] = {"ca": settings.RDS_SSL_CA}
    _truncate_conn = pymysql.connect(**kwargs)
    return _truncate_conn


def _reset_cloud_tables():
    """云上往返很慢，清空数据而不是每条用例都删表重建。

    几十张表逐条 TRUNCATE 会把一次清库变成几十次公网往返。这里在一条连接上一次发完。
    TRUNCATE 用自动提交，避免事务状态把连接池弄坏；失败则丢掉连接并重试一次。
    """
    global _cloud_schema_ready

    names = [table.name for table in Base.metadata.sorted_tables]
    sql = "SET FOREIGN_KEY_CHECKS=0; " + "; ".join(
        f"TRUNCATE TABLE `{name}`" for name in names
    ) + "; SET FOREIGN_KEY_CHECKS=1"
    last_error = None
    for _attempt in (1, 2):
        try:
            if not _cloud_schema_ready:
                Base.metadata.create_all(bind=engine)
                _cloud_schema_ready = True
            conn = _get_truncate_conn()
            cursor = conn.cursor()
            try:
                cursor.execute(sql)
                while cursor.nextset():
                    pass
            finally:
                cursor.close()
            return
        except Exception as exc:  # noqa: BLE001 - 坏连接要丢弃后重试
            last_error = exc
            _cloud_schema_ready = False
            _close_truncate_conn()
            engine.dispose()
    raise last_error


@pytest.fixture(autouse=True)
def forbid_real_cloud_connections():
    """硬性保证任何用例都不会连接真实 RDS / DCS Redis。

    与 disable_real_llm 配合，确保测试环境只使用内存 SQLite 与内存缓存。
    若环境变量泄漏导致接入了真实云服务，直接让用例失败而不是静默出网。
    """
    from app import database as database_module
    from app.cache import cache as app_cache
    from app.config import settings as app_settings

    if CLOUD_TEST:
        assert "mysql" in app_settings.DATABASE_URL, "云上测试必须连接 RDS"
        assert database_module.ACTIVE_DATABASE_BACKEND == "rds", "云上测试不能退回 SQLite"
        assert database_module.DATABASE_FALLBACK is False, "云上测试时 RDS 探活失败"
        assert app_settings.REDIS_URL == "", "云上全量测试仍使用内存缓存"
        assert app_cache._redis is None, "云上全量测试不应连接 Redis"
        yield
        return
    assert app_settings.DATABASE_URL.startswith("sqlite"), "测试不得连接真实 RDS"
    assert app_settings.RDS_HOST == "", "测试不得加载 RDS_HOST"
    assert database_module.ACTIVE_DATABASE_BACKEND == "sqlite", "测试数据库必须是本地 SQLite"
    assert database_module.DATABASE_FALLBACK is False, "测试不应触发 RDS 降级探活"
    assert app_settings.REDIS_URL == "", "测试不得连接真实 DCS Redis"
    assert app_cache._redis is None, "测试缓存必须是内存实现"
    assert app_settings.TIKU_ADAPTER_URL == "", "测试不得连接真实题库服务"
    yield


@pytest.fixture(autouse=True)
def disable_real_llm(monkeypatch):
    """单元测试强制禁用真实 LLM 调用。

    根目录 .env 可能配置了 DeepSeek 密钥，但测试环境必须在导入 app 前把
    LLM_BASE_URL / LLM_API_KEY 置空，避免消耗额度并保证结果稳定。
    这里再做一次防御性断言与实例清理，任何测试都不会发出真实外网请求。
    """
    from app import llm as llm_module
    from app.config import settings as app_settings

    assert app_settings.LLM_BASE_URL == "", "测试环境不应加载 LLM_BASE_URL（会触发真实调用）"
    assert app_settings.LLM_API_KEY == "", "测试环境不应加载 LLM_API_KEY（会触发真实调用）"

    monkeypatch.setattr(llm_module.llm, "base_url", "")
    monkeypatch.setattr(llm_module.llm, "api_key", "")
    assert llm_module.llm.available is False
    yield


@pytest.fixture()
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def api():
    """同步调用异步 ASGI 应用的轻量客户端（starlette TestClient 与 httpx 0.28 不兼容）。"""

    def call(method, path, token=None, **kwargs):
        headers = dict(kwargs.pop("headers", {}) or {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        params = kwargs.pop("params", None)

        async def _run():
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.request(method, path, headers=headers, params=params, **kwargs)

        return asyncio.run(_run())

    return call


@pytest.fixture()
def auth(api):
    response = api(
        "POST",
        "/api/auth/register",
        json={"username": "tester", "password": "secret123", "nickname": "测试同学"},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    return {"token": payload["access_token"], "user": payload["user"]}


@pytest.fixture()
def goal(api, auth):
    response = api(
        "POST",
        "/api/goals",
        token=auth["token"],
        json={
            "exam_name": "大学英语四级",
            "exam_date": (date.today() + timedelta(days=40)).isoformat(),
            "daily_minutes": 90,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


MATERIAL = """# 听力
- 短对话
- 长对话
- 听力篇章

# 阅读
- 选词填空
- 仔细阅读

# 写作
- 议论文结构
- 常用句型
"""


@pytest.fixture()
def imported_points(api, auth, goal):
    response = api(
        "POST",
        f"/api/goals/{goal['id']}/materials/text",
        token=auth["token"],
        json={"filename": "四级大纲", "content": MATERIAL},
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture()
def db_user_goal(db):
    """不经过接口，直接构造用户与目标，供规则层单元测试使用。"""
    user = User(username="direct", password_hash=hash_password("secret123"), nickname="小林")
    db.add(user)
    db.flush()
    goal = Goal(
        user_id=user.id,
        exam_name="CET-4",
        exam_date=date.today() + timedelta(days=30),
        daily_minutes=90,
    )
    db.add(goal)
    db.flush()
    db.commit()
    return user, goal


def add_points(db, goal, names=("听力", "阅读", "写作")):
    created = []
    for index, name in enumerate(names):
        point = KnowledgePoint(goal_id=goal.id, name=name, weight=1.0 + index * 0.5)
        db.add(point)
        db.flush()
        created.append(point)
    db.commit()
    return created