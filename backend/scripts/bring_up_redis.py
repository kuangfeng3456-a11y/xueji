"""开通华为云 DCS Redis，绑定弹性公网 IP，并只对本机放行 6379。

用于本机连华为云做缓存加速（备考方案 / 仪表盘 / 视频检索）。
连接参数合并写回 backend/.env.cloud，不覆盖已有 RDS 配置，不打印密码。
"""

from __future__ import annotations

import importlib.util
import secrets
import string
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.services.huawei_cloud import REGION, use_direct_connection  # noqa: E402

use_direct_connection()

spec = importlib.util.spec_from_file_location(
    "provision_cloud", ROOT / "scripts" / "provision_cloud.py"
)
provision = importlib.util.module_from_spec(spec)
spec.loader.exec_module(provision)

DEFAULT_SPEC = "redis.single.xu1.large.1"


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
    print("已写回连接参数：" + ", ".join(sorted(values)))


def public_ip() -> str:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open("http://checkip.amazonaws.com", timeout=15) as response:
        return response.read().decode().strip()


def client(factory, host: str):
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


def gen_password() -> str:
    pools = [string.ascii_lowercase, string.ascii_uppercase, string.digits, "!@#$%^&*"]
    chars = "".join(pools)
    while True:
        pwd = "".join(secrets.choice(chars) for _ in range(16))
        if all(any(char in pool for char in pwd) for pool in pools):
            return pwd


def create_eip():
    from huaweicloudsdkeip.v2 import EipClient
    from huaweicloudsdkeip.v2.model import (
        CreatePublicipBandwidthOption,
        CreatePublicipOption,
        CreatePublicipRequest,
        CreatePublicipRequestBody,
    )

    eip = client(EipClient, f"https://vpc.{REGION}.myhuaweicloud.com")
    body = CreatePublicipRequestBody(
        bandwidth=CreatePublicipBandwidthOption(
            charge_mode="traffic",
            name="xueji-redis-bw",
            share_type="PER",
            size=5,
        ),
        publicip=CreatePublicipOption(type="5_bgp", alias="xueji-redis"),
    )
    response = eip.create_publicip(CreatePublicipRequest(body=body))
    publicip = getattr(response, "publicip", None)
    address = getattr(publicip, "public_ip_address", None) or ""
    eip_id = getattr(publicip, "id", None) or ""
    if not address or not eip_id:
        raise SystemExit("弹性公网 IP 已申请，但响应里没有地址")
    print(f"弹性公网 IP 已申请：{address}")
    return address, eip_id


def allow_redis(remote: str) -> None:
    from huaweicloudsdkvpc.v2 import VpcClient
    from huaweicloudsdkvpc.v2.model import (
        CreateSecurityGroupRuleOption,
        CreateSecurityGroupRuleRequest,
        CreateSecurityGroupRuleRequestBody,
    )

    vpc = client(VpcClient, f"https://vpc.{REGION}.myhuaweicloud.com")
    option = CreateSecurityGroupRuleOption(
        security_group_id=provision.need("CLOUD_SECURITY_GROUP_ID"),
        direction="ingress",
        ethertype="IPv4",
        protocol="tcp",
        port_range_min=6379,
        port_range_max=6379,
        remote_ip_prefix=f"{remote}/32",
    )
    vpc.create_security_group_rule(
        CreateSecurityGroupRuleRequest(
            body=CreateSecurityGroupRuleRequestBody(security_group_rule=option)
        )
    )
    print(f"安全组已放行本机 {remote} 访问 6379")


def find_existing(dcs):
    from huaweicloudsdkdcs.v2.model import ListInstancesRequest

    name = provision.env("DCS_NAME", "xueji-redis") or "xueji-redis"
    resp = dcs.list_instances(ListInstancesRequest(name=name))
    for raw in getattr(resp, "instances", None) or []:
        data = raw.to_dict() if hasattr(raw, "to_dict") else {}
        status = str(data.get("status") or "")
        if status.upper() in ("RUNNING", "CREATEFAILED", "ERROR"):
            return data
    return None


def wait_running(dcs, instance_id: str, timeout: int = 1800) -> dict:
    from huaweicloudsdkdcs.v2.model import ShowInstanceRequest

    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = dcs.show_instance(ShowInstanceRequest(instance_id=instance_id))
        data = resp.to_dict() if hasattr(resp, "to_dict") else {}
        status = str(data.get("status") or "")
        public_ip = data.get("publicip_address") or data.get("public_ip_address") or ""
        private_ip = data.get("ip") or ""
        print(f"DCS {instance_id} 状态: {status} public={bool(public_ip)}")
        if status.upper() == "RUNNING":
            return {
                "status": status,
                "public_ip": str(public_ip or ""),
                "private_ip": str(private_ip or ""),
                "port": int(data.get("port") or 6379),
            }
        if status.upper() in ("CREATEFAILED", "ERROR"):
            raise SystemExit(f"DCS 创建失败：{status}")
        time.sleep(15)
    raise SystemExit("等待 DCS 可用超时；请到控制台确认实例状态")


def create_instance(dcs, eip_id: str, password: str) -> str:
    from huaweicloudsdkdcs.v2.model import CreateInstanceBody, CreateInstanceRequest

    spec = provision.env("DCS_SPEC_CODE") or DEFAULT_SPEC
    body = CreateInstanceBody(
        name=provision.env("DCS_NAME", "xueji-redis") or "xueji-redis",
        engine="Redis",
        engine_version="5.0",
        capacity=float(provision.env("DCS_CAPACITY", "1") or "1"),
        spec_code=spec,
        az_codes=[provision.az_name(provision.region_name())],
        vpc_id=provision.need("CLOUD_VPC_ID"),
        subnet_id=provision.need("CLOUD_SUBNET_ID"),
        security_group_id=provision.need("CLOUD_SECURITY_GROUP_ID"),
        password=password,
        enable_publicip=True,
        publicip_id=eip_id,
        enterprise_project_id="0",
    )
    resp = dcs.create_instance(CreateInstanceRequest(body=body))
    instances = getattr(resp, "instances", None) or []
    instance_id = (
        getattr(instances[0], "instance_id", None) if instances else None
    ) or getattr(resp, "instance_id", None)
    if not instance_id:
        raise SystemExit(
            f"DCS 创建响应异常: {resp.to_dict() if hasattr(resp, 'to_dict') else resp}"
        )
    print(f"DCS 实例已提交: {instance_id}（规格 {spec}）")
    return str(instance_id)


def bind_public_ip(dcs, instance_id: str, eip_id: str) -> None:
    """若创建时未带上公网，再补绑一次。"""
    from huaweicloudsdkdcs.v2.model import UpdatePublicIpRequest, UpdatePublicIpRequestBody

    try:
        dcs.update_public_ip(
            UpdatePublicIpRequest(
                instance_id=instance_id,
                body=UpdatePublicIpRequestBody(publicip_id=eip_id),
            )
        )
        print("已提交 DCS 公网 IP 绑定")
    except Exception as exc:  # noqa: BLE001
        text = f"{type(exc).__name__}: {exc}"
        print("公网绑定提示：" + text.replace("\n", " ")[:180])


def ping_redis(host: str, port: int, password: str, attempts: int = 10) -> None:
    import redis

    last = None
    for attempt in range(1, attempts + 1):
        try:
            client_redis = redis.Redis(
                host=host,
                port=port,
                password=password,
                db=0,
                socket_connect_timeout=5,
                socket_timeout=5,
                decode_responses=True,
            )
            assert client_redis.ping()
            client_redis.setex("xueji:dcs:ping", 60, "ok")
            print(f"DCS Redis 已可从本机连接（{host}:{port}）")
            return
        except Exception as exc:  # noqa: BLE001
            last = exc
            print(f"Redis 暂不可连（{attempt}/{attempts}）：{type(exc).__name__}")
            time.sleep(10)
    raise SystemExit(f"Redis 连接失败：{type(last).__name__}: {last}")


def main() -> int:
    from huaweicloudsdkdcs.v2 import DcsClient

    dcs = client(DcsClient, f"https://dcs.{REGION}.myhuaweicloud.com")
    existing = find_existing(dcs)
    password = provision.env("DCS_PASSWORD") or provision.env("REDIS_PASSWORD") or gen_password()

    if existing and str(existing.get("status") or "").upper() == "RUNNING":
        instance_id = str(existing.get("instance_id") or existing.get("id") or "")
        print(f"已有运行中的 DCS：{instance_id}")
        info = wait_running(dcs, instance_id, timeout=60)
        public = info["public_ip"]
        if not public:
            address, eip_id = create_eip()
            bind_public_ip(dcs, instance_id, eip_id)
            info = wait_running(dcs, instance_id, timeout=600)
            public = info["public_ip"] or address
    else:
        address, eip_id = create_eip()
        instance_id = create_instance(dcs, eip_id, password)
        info = wait_running(dcs, instance_id)
        public = info["public_ip"] or address
        if not info["public_ip"]:
            bind_public_ip(dcs, instance_id, eip_id)
            info = wait_running(dcs, instance_id, timeout=600)
            public = info["public_ip"] or address

    mine = public_ip()
    try:
        allow_redis(mine)
    except Exception as exc:  # noqa: BLE001
        text = f"{type(exc).__name__}: {exc}"
        if "already exists" in text.lower() or "冲突" in text or "SecurityGroupRule" in text:
            print("安全组里已有相同的 6379 规则")
        else:
            print("安全组放行失败：" + text.replace("\n", " ")[:180])
            return 1

    port = int(info.get("port") or 6379)
    values = {
        "REDIS_PORT": str(port),
        "REDIS_PASSWORD": password,
        "REDIS_DB": "0",
        "DCS_NAME": provision.env("DCS_NAME", "xueji-redis") or "xueji-redis",
        "DCS_SPEC_CODE": provision.env("DCS_SPEC_CODE") or DEFAULT_SPEC,
        "DCS_CAPACITY": provision.env("DCS_CAPACITY", "1") or "1",
        "DCS_PASSWORD": password,
        "DCS_INSTANCE_ID": instance_id,
        "REDIS_PRIVATE_IP": info.get("private_ip") or "",
    }
    # 创建时申请的 EIP 先记下来，供 bind_dcs_public 挂到独享型 ELB。
    if "eip_id" in locals() and eip_id:
        values["REDIS_EIP_ID"] = eip_id
    if "address" in locals() and address:
        values["REDIS_EIP"] = address
        values["REDIS_HOST"] = public or address
    elif public:
        values["REDIS_HOST"] = public
        values["REDIS_EIP"] = public

    if public:
        try:
            ping_redis(public, port, password, attempts=3)
            merge_env(values)
            print("华为云 DCS Redis 已就绪，重启服务后 cache=redis")
            return 0
        except SystemExit:
            print("直连公网不可用（Redis 5.0 常见），稍后用 ELB 绑定")
    else:
        print("DCS 尚时未给出公网地址，稍后用 ELB 绑定")

    merge_env(values)
    print("实例参数已写回。请继续运行：python scripts/bind_dcs_public.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
