# -*- coding: utf-8 -*-
"""释放计费资源之后，按原规格把华为云资源建回来。

同一账号、RDS 回收站保留期内（当前策略 7 天）：
    从回收站恢复 xueji-mysql，演示数据还在。
回收站没有这台实例时（评委使用自己的账号，或已超过保留期）：
    按 MySQL 8.0、rds.mysql.x1.large.2、40GB 云盘新建。
    空库再执行仓库根目录的 start.bat 导入演示数据。
    已从回收站恢复的库不要执行 python -m app.seed --reset。

随后重建 DCS Redis。Redis 5.0 不能直接绑公网时，沿用 bind_dcs_public.py 的 ELB。
最后重建云主机 xueji-app，装上当前仓库的后端和前端。

不打印口令，不调用 write_cloud_env，不删除 VPC、子网、安全组和密钥对。

用法（在 backend 目录，.env.cloud 已填凭证和网络）：
    python scripts/reproduce_cloud.py
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))

from app.config import _load_env_files  # noqa: E402
from app.services.huawei_cloud import REGION, use_direct_connection  # noqa: E402

_load_env_files()
use_direct_connection()

RDS_NAME = "xueji-mysql"
RDS_FLAVOR = "rds.mysql.x1.large.2"
RDS_VOLUME = 40
QUIET_KEYS = {
    "RDS_PASSWORD",
    "REDIS_PASSWORD",
    "DCS_PASSWORD",
    "SECRET_KEY",
    "HUAWEICLOUD_SDK_AK",
    "HUAWEICLOUD_SDK_SK",
    "LLM_API_KEY",
}


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _provision():
    return _load("provision_cloud")


def _reload_cloud_env() -> None:
    """强制把 .env.cloud 写回进程环境。setdefault 不会覆盖已清空的 HOST 键。"""
    path = ROOT / ".env.cloud"
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ[key] = value


def merge_env(values: dict) -> None:
    path = ROOT / ".env.cloud"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    seen = set()
    updated = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            updated.append(line)
            continue
        key = line.split("=", 1)[0].strip()
        if key in values:
            updated.append(f"{key}={values[key]}")
            seen.add(key)
            continue
        updated.append(line)
    for key, value in values.items():
        if key not in seen:
            updated.append(f"{key}={value}")
    path.write_text("\n".join(updated) + "\n", encoding="utf-8")
    shown = [key for key in values if key not in QUIET_KEYS]
    print("已写回：" + ", ".join(shown))


def _client(provision, factory, host: str):
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkcore.region.region import Region

    credentials = BasicCredentials(
        provision.need("HUAWEICLOUD_SDK_AK"),
        provision.need("HUAWEICLOUD_SDK_SK"),
        provision.need("CLOUD_PROJECT_ID"),
    )
    return (
        factory.new_builder()
        .with_credentials(credentials)
        .with_region(Region(REGION, host))
        .build()
    )


def _active_rds(rds) -> dict | None:
    from huaweicloudsdkrds.v3.model import ListInstancesRequest

    response = rds.list_instances(ListInstancesRequest())
    for raw in getattr(response, "instances", None) or []:
        data = raw.to_dict()
        if data.get("name") == RDS_NAME and str(data.get("status") or "") == "ACTIVE":
            return data
    return None


def _recycle_rds(rds) -> dict | None:
    from huaweicloudsdkrds.v3.model import ListRecycleInstancesRequest

    response = rds.list_recycle_instances(ListRecycleInstancesRequest(offset=0, limit=50))
    found = []
    for raw in getattr(response, "instances", None) or []:
        data = raw.to_dict()
        if data.get("name") == RDS_NAME:
            found.append(data)
    if not found:
        return None
    found.sort(key=lambda item: str(item.get("deleted_at") or ""), reverse=True)
    return found[0]


def _wait_recycle(rds, timeout: int = 900) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        item = _recycle_rds(rds)
        if item is None:
            raise SystemExit("回收站里的 xueji-mysql 已不在，停止恢复")
        status = str(item.get("recycle_status") or "")
        print(f"回收站备份状态: {status or '未知'}")
        if status == "COMPLETED" and item.get("recycle_backup_id"):
            return item
        if status == "FAILED":
            raise SystemExit("回收站备份失败，不能恢复原库")
        time.sleep(20)
    raise SystemExit("回收站备份仍未完成")


def _wait_active(rds, instance_id: str, timeout: int = 1800) -> dict:
    from huaweicloudsdkrds.v3.model import ListInstancesRequest

    deadline = time.time() + timeout
    while time.time() < deadline:
        response = rds.list_instances(ListInstancesRequest(id=instance_id))
        for raw in getattr(response, "instances", None) or []:
            data = raw.to_dict()
            status = str(data.get("status") or "")
            print(f"RDS 状态: {status}")
            if status == "ACTIVE":
                return data
            if "FAIL" in status:
                raise SystemExit(f"RDS 创建失败：{status}")
        time.sleep(15)
    raise SystemExit("等待 RDS 可用超时")


def _restore_rds(rds, provision, item: dict) -> str:
    from huaweicloudsdkrds.v3.model import (
        BackupStrategy,
        ChargeInfo,
        CreateRestoreInstanceRequest,
        CreateRestoreInstanceRequestBody,
        Datastore,
        RestorePoint,
        Volume,
    )

    flavor = provision.env("RDS_FLAVOR") or RDS_FLAVOR
    volume_size = max(RDS_VOLUME, int(item.get("volume_size") or RDS_VOLUME))
    # 回收站里常见 SSD；创建接口要 CLOUDSSD / ULTRAHIGH 等编码
    raw_type = str(item.get("volume_type") or "CLOUDSSD").upper()
    volume_type = {
        "SSD": "CLOUDSSD",
        "CLOUDSSD": "CLOUDSSD",
        "ULTRAHIGH": "ULTRAHIGH",
        "ESSD": "ESSD",
        "LOCALSSD": "LOCALSSD",
    }.get(raw_type, "CLOUDSSD")
    password = provision.env("RDS_PASSWORD") or provision.gen_password()
    body = CreateRestoreInstanceRequestBody(
        name=RDS_NAME,
        datastore=Datastore(type="MySQL", version="8.0"),
        port=int(provision.env("RDS_PORT", "3306") or "3306"),
        password=password,
        backup_strategy=BackupStrategy(start_time="02:00-03:00", keep_days=7),
        flavor_ref=flavor,
        volume=Volume(type=volume_type, size=volume_size),
        region=REGION,
        availability_zone=provision.az_name(REGION),
        vpc_id=provision.need("CLOUD_VPC_ID"),
        subnet_id=provision.need("CLOUD_SUBNET_ID"),
        security_group_id=provision.need("CLOUD_SECURITY_GROUP_ID"),
        charge_info=ChargeInfo(charge_mode="postPaid"),
        restore_point=RestorePoint(
            instance_id=str(item.get("id") or ""),
            type="backup",
            backup_id=str(item.get("recycle_backup_id") or ""),
        ),
    )
    response = rds.create_restore_instance(CreateRestoreInstanceRequest(body=body))
    created = getattr(response, "instance", None)
    instance_id = getattr(created, "id", None) if created else None
    if not instance_id:
        raise SystemExit("回收站恢复已提交，但响应里没有新实例")
    print("已从回收站提交恢复，演示数据会回到新实例")
    if not provision.env("RDS_PASSWORD"):
        merge_env({"RDS_PASSWORD": password})
    return str(instance_id)


def _publish_rds(instance_id: str, data: dict, source: str) -> str:
    from huaweicloudsdkrds.v3 import RdsClient

    provision = _provision()
    bring = _load("bring_up_rds")
    private = ""
    privs = data.get("private_ips") or []
    pubs = data.get("public_ips") or []
    if privs:
        private = str(privs[0])
    if pubs:
        public = str(pubs[0])
    else:
        address, eip_id = bring.create_eip()
        bring.attach_eip(instance_id, address, eip_id)
        public, seen_private = bring.wait_public(
            _client(provision, RdsClient, f"https://rds.{REGION}.myhuaweicloud.com"),
            instance_id,
        )
        if seen_private:
            private = seen_private
    try:
        bring.allow_mysql(bring.public_ip())
    except Exception as exc:  # noqa: BLE001
        text = f"{type(exc).__name__}: {exc}"
        if "already" in text.lower() or "冲突" in text or "409" in text:
            print("安全组里已有 3306 规则")
        else:
            print("安全组放行失败：" + text.replace("\n", " ")[:180])
    try:
        bring.connect_database(public)
    except Exception as exc:  # noqa: BLE001
        print(f"本机暂未连上数据库：{type(exc).__name__}。云主机仍可走内网。")
    merge_env(
        {
            "RDS_HOST": public,
            "RDS_PRIVATE_IP": private,
            "RDS_PORT": provision.env("RDS_PORT", "3306") or "3306",
            "RDS_USER": provision.env("RDS_USER", "root") or "root",
            "RDS_DATABASE": provision.env("RDS_DATABASE", "xueji") or "xueji",
            "RDS_NAME": RDS_NAME,
            "RDS_INSTANCE_ID": instance_id,
            "RDS_FLAVOR": provision.env("RDS_FLAVOR") or RDS_FLAVOR,
            "RDS_VOLUME_SIZE": str(RDS_VOLUME),
        }
    )
    if source == "recycle":
        print("数据库来自回收站，请不要执行 python -m app.seed --reset")
    elif source == "new":
        print("这是空库。导入演示数据请在仓库根目录执行 start.bat")
    return private


def ensure_rds() -> str:
    provision = _provision()
    from huaweicloudsdkrds.v3 import RdsClient

    rds = _client(provision, RdsClient, f"https://rds.{REGION}.myhuaweicloud.com")
    active = _active_rds(rds)
    if active:
        print("RDS 已在运行，补齐公网地址")
        return _publish_rds(str(active.get("id") or ""), active, "active")

    restored = False
    try:
        item = _recycle_rds(rds)
    except Exception as exc:  # noqa: BLE001
        print(f"查询回收站失败，改为新建：{type(exc).__name__}")
        item = None
    if item:
        print("在回收站找到 xueji-mysql，保留到 " + str(item.get("retained_until") or "未知"))
        ready = item if str(item.get("recycle_status") or "") == "COMPLETED" else _wait_recycle(rds)
        instance_id = _restore_rds(rds, provision, ready)
        restored = True
    else:
        print("回收站没有 xueji-mysql，按原规格新建")
        os.environ["RDS_FLAVOR"] = provision.env("RDS_FLAVOR") or RDS_FLAVOR
        os.environ["RDS_VOLUME_SIZE"] = provision.env("RDS_VOLUME_SIZE") or str(RDS_VOLUME)

        class Args:
            timeout = 1800

        created = provision.ensure_rds(rds, Args())
        instance_id = str(created.pop("RDS_INSTANCE_ID"))
        if created.get("RDS_PASSWORD") and not provision.env("RDS_PASSWORD"):
            merge_env({"RDS_PASSWORD": created["RDS_PASSWORD"]})
    data = _wait_active(rds, instance_id)
    return _publish_rds(instance_id, data, "recycle" if restored else "new")


def ensure_redis() -> str:
    bring = _load("bring_up_redis")
    code = bring.main()
    if code not in (0, None):
        raise SystemExit(f"DCS 创建未完成，退出码 {code}")
    _reload_cloud_env()
    provision = _provision()
    host = provision.env("REDIS_HOST")
    password = provision.env("REDIS_PASSWORD") or provision.env("DCS_PASSWORD")
    port = int(provision.env("REDIS_PORT", "6379") or "6379")
    if host and password and _ping_redis(host, port, password):
        print("DCS 公网已可连接")
        return provision.env("REDIS_PRIVATE_IP")
    print("Redis 5.0 改为通过 ELB 开放公网")
    bind = _load("bind_dcs_public")
    bind_code = bind.main()
    if bind_code not in (0, None):
        raise SystemExit(f"ELB 绑定未完成，退出码 {bind_code}")
    _reload_cloud_env()
    return _provision().env("REDIS_PRIVATE_IP")


def _ping_redis(host: str, port: int, password: str) -> bool:
    try:
        import redis

        client = redis.Redis(
            host=host,
            port=port,
            password=password,
            socket_connect_timeout=5,
            socket_timeout=5,
        )
        return bool(client.ping())
    except Exception:
        return False


def _server_status(host_mod) -> str:
    from huaweicloudsdkecs.v2.model import ListServersDetailsRequest

    response = host_mod.ecs_client().list_servers_details(
        ListServersDetailsRequest(name=host_mod.SERVER_NAME)
    )
    servers = getattr(response, "servers", None) or []
    if not servers:
        return ""
    return str(getattr(servers[0], "status", "") or "")


def ensure_host() -> str:
    host_mod = _load("bring_up_app_host")
    status = _server_status(host_mod)
    if status.upper() != "ACTIVE":
        if not status:
            ecs = host_mod.ecs_client()
            host_mod.ensure_key(ecs)
            host_mod.open_web_port()
            host_mod.create(ecs)
        print("等待云主机出现公网地址")
    public = ""
    for _ in range(40):
        try:
            public, _private = host_mod.host_addresses()
            if _server_status(host_mod).upper() == "ACTIVE" and public:
                break
        except SystemExit:
            public = ""
        time.sleep(15)
    if not public:
        raise SystemExit("云主机公网地址超时")
    host_mod.allow_deploy()
    return public


def _write_server_env(path: Path, rds_private: str, redis_private: str) -> None:
    source = ROOT / ".env.cloud"
    lines = source.read_text(encoding="utf-8").splitlines() if source.exists() else []
    overlay = {"APP_ENV": "production"}
    if rds_private:
        overlay["RDS_INTRANET_HOST"] = rds_private
    if redis_private:
        overlay["REDIS_INTRANET_HOST"] = redis_private
    seen = set()
    updated = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            updated.append(line)
            continue
        key = line.split("=", 1)[0].strip()
        if key in overlay:
            updated.append(f"{key}={overlay[key]}")
            seen.add(key)
            continue
        updated.append(line)
    for key, value in overlay.items():
        if key not in seen:
            updated.append(f"{key}={value}")
    path.write_text("\n".join(updated) + "\n", encoding="utf-8")


def _pack_app(tar_path: Path) -> None:
    dist = REPO / "frontend" / "dist"
    if not dist.exists():
        raise SystemExit("缺少 frontend/dist，请先构建前端再复现云主机上的页面")
    if tar_path.exists():
        tar_path.unlink()
    tar = shutil.which("tar") or "tar"
    command = [
        tar,
        "-cf",
        str(tar_path),
        "--exclude=backend/.venv",
        "--exclude=backend/uploads",
        "--exclude=backend/.env",
        "--exclude=backend/.env.cloud",
        "--exclude=*.pem",
        "--exclude=backend/.xueji-app.addr",
        "--exclude=backend/.xueji-app.env",
        "--exclude=backend/.xueji-app.pass",
        "--exclude=__pycache__",
        "-C",
        str(REPO),
        "backend",
        "frontend/dist",
    ]
    subprocess.run(command, check=True)


def _ssh(public: str, pem: Path, remote_command: str) -> None:
    ssh = shutil.which("ssh") or "ssh"
    subprocess.run(
        [
            ssh,
            "-i",
            str(pem),
            "-o",
            "StrictHostKeyChecking=accept-new",
            "-o",
            "IdentitiesOnly=yes",
            "-o",
            "ConnectTimeout=15",
            f"root@{public}",
            remote_command,
        ],
        check=True,
    )


def _scp(public: str, pem: Path, source: Path, target: str) -> None:
    scp = shutil.which("scp") or "scp"
    subprocess.run(
        [
            scp,
            "-i",
            str(pem),
            "-o",
            "StrictHostKeyChecking=accept-new",
            "-o",
            "IdentitiesOnly=yes",
            str(source),
            f"root@{public}:{target}",
        ],
        check=True,
    )


def _lock_key(pem: Path) -> None:
    if os.name != "nt":
        pem.chmod(0o600)
        return
    user = os.environ.get("USERNAME") or ""
    subprocess.run(["icacls", str(pem), "/inheritance:r"], check=False, capture_output=True)
    if user:
        subprocess.run(["icacls", str(pem), "/grant:r", f"{user}:(R)"], check=False, capture_output=True)


def deploy_app(public: str, rds_private: str, redis_private: str) -> None:
    pem = ROOT / ".xueji-app.pem"
    if not pem.exists():
        print("云主机已创建。本机没有登录私钥，跳过应用安装。")
        return
    _lock_key(pem)
    temp = Path(tempfile.gettempdir())
    tar_path = temp / "xueji-app.tar"
    env_path = temp / "xueji-app.env"
    _pack_app(tar_path)
    _write_server_env(env_path, rds_private, redis_private)
    print("等待 SSH")
    last = None
    for _ in range(20):
        try:
            _ssh(public, pem, "echo ready")
            break
        except subprocess.CalledProcessError as exc:
            last = exc
            time.sleep(10)
    else:
        raise SystemExit(f"SSH 未就绪：{last}")
    _scp(public, pem, tar_path, "/root/xueji-app.tar")
    _scp(public, pem, env_path, "/root/xueji-app.env")
    _scp(public, pem, ROOT / "scripts" / "install_app_host.sh", "/root/install_app_host.sh")
    _ssh(public, pem, "sed -i 's/\\r$//' /root/install_app_host.sh && bash /root/install_app_host.sh")
    url = f"http://{public}:8000/api/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(10):
        try:
            with opener.open(url, timeout=8) as response:
                print(response.read().decode("utf-8", errors="replace"))
            print(f"应用地址 http://{public}:8000")
            return
        except Exception:
            time.sleep(3)
    print(f"安装命令已执行。请稍后打开 http://{public}:8000")


def main() -> int:
    print("---- RDS ----")
    rds_private = ensure_rds()
    print("---- Redis ----")
    redis_private = ensure_redis()
    print("---- 云主机 ----")
    public = ensure_host()
    print("---- 应用 ----")
    deploy_app(public, rds_private, redis_private)
    print("复现完成。公网地址写在 backend/.xueji-app.addr，每次重建云主机都会变。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
