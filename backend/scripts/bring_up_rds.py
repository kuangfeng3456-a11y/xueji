"""创建按需 RDS，绑定弹性公网 IP，并只对本机地址开放 3306。

不打印密码。连接地址写回 backend/.env.cloud，保留已有的 AK 和网络参数。
"""

import importlib.util
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.services.huawei_cloud import REGION, use_direct_connection  # noqa: E402

use_direct_connection()

spec = importlib.util.spec_from_file_location("provision_cloud", ROOT / "scripts" / "provision_cloud.py")
provision = importlib.util.module_from_spec(spec)
spec.loader.exec_module(provision)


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
    print("已写回连接参数：" + ", ".join(values))


def public_ip() -> str:
    # 本机系统代理会让 HTTP 出口和直连 MySQL 的出口不是同一个地址。
    # 安全组必须放行直连地址，否则关掉全网规则后数据库会超时。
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
            name="xueji-rds-bw",
            share_type="PER",
            size=5,
        ),
        publicip=CreatePublicipOption(type="5_bgp", alias="xueji-rds"),
    )
    response = eip.create_publicip(CreatePublicipRequest(body=body))
    publicip = getattr(response, "publicip", None)
    address = getattr(publicip, "public_ip_address", None) or ""
    eip_id = getattr(publicip, "id", None) or ""
    if not address or not eip_id:
        raise SystemExit("弹性公网 IP 已申请，但响应里没有地址")
    print(f"弹性公网 IP 已申请：{address}")
    return address, eip_id


def attach_eip(instance_id: str, address: str, eip_id: str) -> None:
    from huaweicloudsdkrds.v3 import RdsClient
    from huaweicloudsdkrds.v3.model import AttachEipRequest, BindEipRequest

    rds = client(RdsClient, f"https://rds.{REGION}.myhuaweicloud.com")
    rds.attach_eip(
        AttachEipRequest(
            instance_id=instance_id,
            body=BindEipRequest(public_ip=address, public_ip_id=eip_id, is_bind=True),
        )
    )
    print("弹性公网 IP 已提交绑定到 RDS")


def allow_mysql(remote: str) -> None:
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
        port_range_min=3306,
        port_range_max=3306,
        remote_ip_prefix=f"{remote}/32",
    )
    vpc.create_security_group_rule(
        CreateSecurityGroupRuleRequest(
            body=CreateSecurityGroupRuleRequestBody(security_group_rule=option)
        )
    )
    print(f"安全组已放行本机 {remote} 访问 3306")


def create_database(host: str) -> None:
    import pymysql

    user = provision.env("RDS_USER", "root") or "root"
    password = provision.need("RDS_PASSWORD")
    name = provision.env("RDS_DATABASE", "xueji") or "xueji"
    connection = pymysql.connect(
        host=host,
        port=int(provision.env("RDS_PORT", "3306") or "3306"),
        user=user,
        password=password,
        connect_timeout=20,
        charset="utf8mb4",
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        connection.commit()
    finally:
        connection.close()
    print(f"数据库 {name} 已就绪")


def wait_public(rds, instance_id: str, timeout: int = 300) -> tuple:
    import time
    from huaweicloudsdkrds.v3.model import ListInstancesRequest

    deadline = time.time() + timeout
    private = ""
    while time.time() < deadline:
        resp = rds.list_instances(ListInstancesRequest(id=instance_id))
        for raw in getattr(resp, "instances", None) or []:
            data = raw.to_dict() if hasattr(raw, "to_dict") else {}
            pubs = data.get("public_ips") or []
            privs = data.get("private_ips") or []
            if privs:
                private = str(privs[0])
            print(f"等待公网绑定… status={data.get('status')} public={bool(pubs)}")
            if pubs:
                return str(pubs[0]), private
        time.sleep(8)
    raise SystemExit("绑定公网超时，请到控制台确认 EIP 是否已挂到 RDS")


def connect_database(host: str, attempts: int = 8) -> None:
    import time

    last = None
    for attempt in range(1, attempts + 1):
        try:
            create_database(host)
            return
        except Exception as exc:
            last = exc
            print(f"数据库暂不可连（{attempt}/{attempts}）：{type(exc).__name__}")
            time.sleep(15)
    raise SystemExit(f"数据库连接失败：{type(last).__name__}: {last}")


def main() -> int:
    class Args:
        timeout = 1800

    rds_client, _dcs = provision.clients()
    created = provision.ensure_rds(rds_client, Args())
    instance_id = created.pop("RDS_INSTANCE_ID")
    private_ip = created.get("RDS_HOST") or ""
    address, eip_id = create_eip()
    attach_eip(instance_id, address, eip_id)
    address, seen_private = wait_public(rds_client, instance_id)
    if seen_private:
        private_ip = seen_private
    mine = public_ip()
    try:
        allow_mysql(mine)
    except Exception as exc:
        text = f"{type(exc).__name__}: {exc}"
        if "already exists" in text.lower() or "冲突" in text or "Security group rule" in text:
            print("安全组里已有相同的 3306 规则")
        else:
            print("安全组放行失败：" + text.replace("\n", " ")[:180])
            return 1
    connect_database(address)
    created["RDS_HOST"] = address
    created["RDS_PRIVATE_IP"] = private_ip
    created["RDS_INSTANCE_ID"] = instance_id
    created["RDS_PORT"] = provision.env("RDS_PORT", "3306") or "3306"
    created["RDS_USER"] = provision.env("RDS_USER", "root") or "root"
    merge_env(created)
    print("RDS 已可从本机连接")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
