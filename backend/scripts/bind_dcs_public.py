"""为已有 DCS Redis 绑定独享型 ELB，开通本机可连的公网访问。

Redis 5.0 不能直接绑 EIP，需：独享型 ELB（开启 IP 类型后端）+ EIP → UpdatePublicIp(elb_id)。
成功后把 REDIS_HOST / REDIS_PORT 写回 .env.cloud。
"""

from __future__ import annotations

import importlib.util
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

# 独享型网络型（TCP）较小规格
L4_FLAVOR = "739d8b0a-bb91-4f2c-b073-0563fa240142"  # L4_flavor.elb.s2.small


def _require_ids() -> tuple[str, str, str]:
    dcs_id = provision.env("DCS_INSTANCE_ID")
    eip_id = provision.env("REDIS_EIP_ID")
    eip_addr = provision.env("REDIS_EIP") or provision.env("REDIS_HOST")
    missing = [name for name, value in (
        ("DCS_INSTANCE_ID", dcs_id),
        ("REDIS_EIP_ID", eip_id),
        ("REDIS_EIP/REDIS_HOST", eip_addr),
    ) if not value]
    if missing:
        raise SystemExit("缺少 " + "、".join(missing) + "，请先跑 bring_up_redis.py")
    return dcs_id, eip_id, eip_addr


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
    print("已写回：" + ", ".join(sorted(values)))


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


def my_ip() -> str:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open("http://checkip.amazonaws.com", timeout=15) as response:
        return response.read().decode().strip()


def subnet_cidr_id() -> str:
    """ELB 的 vip_subnet_cidr_id 需要 neutron 子网 ID。"""
    from huaweicloudsdkvpc.v2 import VpcClient
    from huaweicloudsdkvpc.v2.model import ShowSubnetRequest

    vpc = client(VpcClient, f"https://vpc.{REGION}.myhuaweicloud.com")
    subnet_id = provision.need("CLOUD_SUBNET_ID")
    resp = vpc.show_subnet(ShowSubnetRequest(subnet_id=subnet_id))
    data = resp.subnet.to_dict() if hasattr(resp, "subnet") else {}
    # neutron_subnet_id 优先；没有则用原 id
    return str(data.get("neutron_subnet_id") or data.get("id") or subnet_id)


def create_elb(eip_id: str) -> tuple[str, str]:
    from huaweicloudsdkelb.v3 import ElbClient
    from huaweicloudsdkelb.v3.model import (
        CreateLoadBalancerOption,
        CreateLoadBalancerRequest,
        CreateLoadBalancerRequestBody,
        ListLoadBalancersRequest,
    )

    elb = client(ElbClient, f"https://elb.{REGION}.myhuaweicloud.com")
    # 复用已有
    existing = elb.list_load_balancers(ListLoadBalancersRequest(name=["xueji-redis-elb"]))
    for raw in getattr(existing, "loadbalancers", None) or []:
        data = raw.to_dict()
        print(f"复用已有 ELB：{data.get('id')}")
        return str(data.get("id")), str(data.get("vip_address") or "")

    az = provision.env("CLOUD_AVAILABILITY_ZONE") or f"{REGION}a"
    body = CreateLoadBalancerRequestBody(
        loadbalancer=CreateLoadBalancerOption(
            name="xueji-redis-elb",
            description="xueji DCS public access",
            vpc_id=provision.need("CLOUD_VPC_ID"),
            vip_subnet_cidr_id=subnet_cidr_id(),
            availability_zone_list=[az],
            l4_flavor_id=L4_FLAVOR,
            ip_target_enable=True,
            publicip_ids=[eip_id],
            enterprise_project_id="0",
        )
    )
    resp = elb.create_load_balancer(CreateLoadBalancerRequest(body=body))
    lb = getattr(resp, "loadbalancer", None)
    data = lb.to_dict() if lb and hasattr(lb, "to_dict") else {}
    lb_id = str(data.get("id") or "")
    vip = str(data.get("vip_address") or "")
    if not lb_id:
        raise SystemExit(f"创建 ELB 失败：{resp}")
    print(f"独享型 ELB 已创建：{lb_id}")
    return lb_id, vip


def bind_dcs(dcs_id: str, elb_id: str) -> None:
    from huaweicloudsdkdcs.v2 import DcsClient
    from huaweicloudsdkdcs.v2.model import UpdatePublicIpRequest, UpdatePublicIpRequestBody

    dcs = client(DcsClient, f"https://dcs.{REGION}.myhuaweicloud.com")
    resp = dcs.update_public_ip(
        UpdatePublicIpRequest(
            instance_id=dcs_id,
            body=UpdatePublicIpRequestBody(elb_id=elb_id),
        )
    )
    job = getattr(resp, "job_id", None)
    print(f"已提交 DCS 公网绑定任务：{job or 'ok'}")


def wait_public(dcs_id: str, timeout: int = 600) -> dict:
    from huaweicloudsdkdcs.v2 import DcsClient
    from huaweicloudsdkdcs.v2.model import ShowInstanceRequest

    dcs = client(DcsClient, f"https://dcs.{REGION}.myhuaweicloud.com")
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = dcs.show_instance(ShowInstanceRequest(instance_id=dcs_id))
        data = resp.to_dict() if hasattr(resp, "to_dict") else {}
        enabled = bool(data.get("enable_publicip"))
        public_ip = data.get("publicip_address") or ""
        print(f"等待公网… enable={enabled} ip={public_ip or '-'}")
        if enabled and public_ip:
            return data
        time.sleep(10)
    raise SystemExit("等待 DCS 公网地址超时")


def allow_elb_port(remote: str, port: int) -> None:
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
        port_range_min=port,
        port_range_max=port,
        remote_ip_prefix=f"{remote}/32",
    )
    try:
        vpc.create_security_group_rule(
            CreateSecurityGroupRuleRequest(
                body=CreateSecurityGroupRuleRequestBody(security_group_rule=option)
            )
        )
        print(f"安全组已放行本机 {remote} 访问 {port}")
    except Exception as exc:  # noqa: BLE001
        text = f"{type(exc).__name__}: {exc}"
        if "already" in text.lower() or "冲突" in text:
            print(f"安全组 {port} 规则已存在")
        else:
            print("安全组提示：" + text.replace("\n", " ")[:160])


def ping(host: str, port: int, password: str) -> None:
    import redis

    client_redis = redis.Redis(
        host=host,
        port=port,
        password=password,
        db=0,
        socket_connect_timeout=8,
        socket_timeout=8,
        decode_responses=True,
    )
    assert client_redis.ping()
    client_redis.setex("xueji:dcs:ping", 60, "ok")
    print(f"DCS 公网可用：{host}:{port}")


def main() -> int:
    password = provision.env("DCS_PASSWORD") or provision.env("REDIS_PASSWORD")
    if not password:
        raise SystemExit("缺少 DCS_PASSWORD / REDIS_PASSWORD，请先保留 bring_up_redis 生成的口令")
    dcs_id, eip_id, eip_addr = _require_ids()

    lb_id, _vip = create_elb(eip_id)
    bind_dcs(dcs_id, lb_id)
    data = wait_public(dcs_id)
    public_ip = str(data.get("publicip_address") or eip_addr)
    # 公网端口：DCS 绑定 ELB 后通常在连接信息里；先试 6379，再扫常见监听端口
    port = 6379
    listeners = data.get("listeners") or data.get("publicip_listeners") or []
    if isinstance(listeners, list) and listeners:
        first = listeners[0] if isinstance(listeners[0], dict) else {}
        port = int(first.get("port") or first.get("protocol_port") or port)

    # 从 ELB 拉监听器端口（DCS 自动创建 listener-master-*）
    try:
        from huaweicloudsdkelb.v3 import ElbClient
        from huaweicloudsdkelb.v3.model import ListListenersRequest

        elb = client(ElbClient, f"https://elb.{REGION}.myhuaweicloud.com")
        resp = elb.list_listeners(ListListenersRequest(loadbalancer_id=[lb_id]))
        for raw in getattr(resp, "listeners", None) or []:
            item = raw.to_dict()
            name = str(item.get("name") or "")
            if "master" in name or item.get("protocol") == "TCP":
                port = int(item.get("protocol_port") or port)
                if "master" in name:
                    break
        print(f"ELB 监听端口：{port}")
    except Exception as exc:  # noqa: BLE001
        print(f"读取监听器失败，沿用 {port}：{type(exc).__name__}")

    allow_elb_port(my_ip(), port)
    # 稍等健康检查
    for attempt in range(1, 12):
        try:
            ping(public_ip, port, password)
            break
        except Exception as exc:  # noqa: BLE001
            print(f"探测中（{attempt}/11）：{type(exc).__name__}")
            time.sleep(10)
    else:
        raise SystemExit("公网 Redis 仍不可连，请到控制台确认 ELB 健康检查")

    merge_env(
        {
            "REDIS_HOST": public_ip,
            "REDIS_PORT": str(port),
            "REDIS_PASSWORD": password,
            "REDIS_DB": "0",
            "DCS_INSTANCE_ID": dcs_id,
            "DCS_ELB_ID": lb_id,
            "REDIS_EIP": public_ip,
            "REDIS_EIP_ID": eip_id,
        }
    )
    print("华为云 DCS 公网加速已打通")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
