# -*- coding: utf-8 -*-
"""按需创建学迹的云主机，供赛题一「应用部署在华为云上」使用。

不打印私钥、口令、数据库地址。私钥写入 backend/.xueji-app.pem（已在 gitignore 的 *.pem 中）。
"""
import base64
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import _load_env_files  # noqa: E402
from app.services.huawei_cloud import REGION, _credentials, use_direct_connection  # noqa: E402

_load_env_files()
use_direct_connection()

KEY_PATH = ROOT / ".xueji-app.pem"
KEY_NAME = "xueji-app"
SERVER_NAME = "xueji-app"
IMAGE_ID = "89ac6e18-d938-4b0d-b038-bcdb03a1b87f"
FLAVORS = ["s6.small.1", "t6.small.1", "sn3.small.1"]
USER_DATA = base64.b64encode(
    b"""#cloud-config
packages:
  - python3
  - python3-venv
  - python3-pip
runcmd:
  - mkdir -p /opt/xueji
  - chown ubuntu:ubuntu /opt/xueji
"""
).decode()


def env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"缺少 {name}")
    return value


def ecs_client():
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkcore.region.region import Region
    from huaweicloudsdkecs.v2 import EcsClient

    ak, sk, project = _credentials()
    return EcsClient.new_builder().with_credentials(
        BasicCredentials(ak, sk, project)
    ).with_region(Region(REGION, f"https://ecs.{REGION}.myhuaweicloud.com")).build()


def ensure_key(ecs) -> None:
    from huaweicloudsdkecs.v2.model import (
        NovaCreateKeypairOption,
        NovaCreateKeypairRequest,
        NovaCreateKeypairRequestBody,
    )

    if KEY_PATH.exists() and KEY_PATH.stat().st_size > 0:
        print("已有本机登录私钥，继续使用")
        return
    created = ecs.nova_create_keypair(
        NovaCreateKeypairRequest(
            body=NovaCreateKeypairRequestBody(
                keypair=NovaCreateKeypairOption(name=KEY_NAME)
            )
        )
    )
    private = created.keypair.private_key
    KEY_PATH.write_text(private.replace("\r\n", "\n"), encoding="utf-8")
    print("已生成登录私钥并写在本机，不入库")


def open_web_port() -> None:
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkcore.region.region import Region
    from huaweicloudsdkvpc.v2 import VpcClient
    from huaweicloudsdkvpc.v2.model import (
        CreateSecurityGroupRuleOption,
        CreateSecurityGroupRuleRequest,
        CreateSecurityGroupRuleRequestBody,
    )

    ak, sk, project = _credentials()
    vpc = VpcClient.new_builder().with_credentials(
        BasicCredentials(ak, sk, project)
    ).with_region(Region(REGION, f"https://vpc.{REGION}.myhuaweicloud.com")).build()
    try:
        vpc.create_security_group_rule(
            CreateSecurityGroupRuleRequest(
                body=CreateSecurityGroupRuleRequestBody(
                    security_group_rule=CreateSecurityGroupRuleOption(
                        security_group_id=env("CLOUD_SECURITY_GROUP_ID"),
                        direction="ingress",
                        ethertype="IPv4",
                        protocol="tcp",
                        port_range_min=8000,
                        port_range_max=8000,
                        remote_ip_prefix="0.0.0.0/0",
                    )
                )
            )
        )
        print("安全组已放行 8000")
    except Exception as exc:
        text = str(exc)
        if "already exists" in text or "重复" in text or "409" in text:
            print("安全组已有 8000 规则")
            return
        raise


def create(ecs) -> None:
    from huaweicloudsdkecs.v2.model import (
        CreateServersRequest,
        CreateServersRequestBody,
        PrePaidServer,
        PrePaidServerEip,
        PrePaidServerEipBandwidth,
        PrePaidServerExtendParam,
        PrePaidServerNic,
        PrePaidServerPublicip,
        PrePaidServerRootVolume,
        PrePaidServerSecurityGroup,
    )

    server = PrePaidServer(
        image_ref=IMAGE_ID,
        flavor_ref=FLAVORS[0],
        name=SERVER_NAME,
        key_name=KEY_NAME,
        vpcid=env("CLOUD_VPC_ID"),
        nics=[PrePaidServerNic(subnet_id=env("CLOUD_SUBNET_ID"))],
        security_groups=[PrePaidServerSecurityGroup(id=env("CLOUD_SECURITY_GROUP_ID"))],
        availability_zone=os.getenv("CLOUD_AVAILABILITY_ZONE", f"{REGION}a"),
        root_volume=PrePaidServerRootVolume(volumetype="GPSSD", size=40),
        publicip=PrePaidServerPublicip(
            eip=PrePaidServerEip(
                iptype="5_bgp",
                bandwidth=PrePaidServerEipBandwidth(size=5, sharetype="PER", chargemode="traffic"),
            ),
            delete_on_termination=True,
        ),
        extendparam=PrePaidServerExtendParam(charging_mode="postPaid"),
        count=1,
        user_data=USER_DATA,
        description="xueji contest app host",
    )
    last = None
    for flavor in FLAVORS:
        server.flavor_ref = flavor
        try:
            resp = ecs.create_servers(
                CreateServersRequest(body=CreateServersRequestBody(dry_run=False, server=server))
            )
            print("已提交云主机", flavor, "job", getattr(resp, "job_id", None) or "ok")
            return
        except Exception as exc:
            last = exc
            print("规格不可用", flavor)
    raise SystemExit(last)


def allow_from(port: int, remote: str) -> None:
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkcore.region.region import Region
    from huaweicloudsdkvpc.v2 import VpcClient
    from huaweicloudsdkvpc.v2.model import (
        CreateSecurityGroupRuleOption,
        CreateSecurityGroupRuleRequest,
        CreateSecurityGroupRuleRequestBody,
    )

    ak, sk, project = _credentials()
    vpc = VpcClient.new_builder().with_credentials(
        BasicCredentials(ak, sk, project)
    ).with_region(Region(REGION, f"https://vpc.{REGION}.myhuaweicloud.com")).build()
    try:
        vpc.create_security_group_rule(
            CreateSecurityGroupRuleRequest(
                body=CreateSecurityGroupRuleRequestBody(
                    security_group_rule=CreateSecurityGroupRuleOption(
                        security_group_id=env("CLOUD_SECURITY_GROUP_ID"),
                        direction="ingress",
                        ethertype="IPv4",
                        protocol="tcp",
                        port_range_min=port,
                        port_range_max=port,
                        remote_ip_prefix=f"{remote}/32",
                    )
                )
            )
        )
        print(f"安全组已放行 {port}")
    except Exception as exc:
        text = str(exc)
        if "already exists" in text or "重复" in text or "409" in text:
            print(f"安全组已有 {port} 规则")
            return
        raise


def host_addresses() -> tuple:
    from huaweicloudsdkecs.v2.model import ListServersDetailsRequest

    ecs = ecs_client()
    resp = ecs.list_servers_details(ListServersDetailsRequest(name=SERVER_NAME))
    servers = getattr(resp, "servers", None) or []
    if not servers:
        raise SystemExit("还没有云主机")
    public = ""
    private = ""
    for nets in (getattr(servers[0], "addresses", None) or {}).values():
        for item in nets:
            if getattr(item, "os_ext_ip_stype", "") == "floating":
                public = item.addr
            else:
                private = item.addr
    if not public:
        raise SystemExit("云主机还没有公网地址")
    KEY_PATH.with_name(".xueji-app.addr").write_text(public, encoding="utf-8")
    return public, private


def allow_deploy() -> None:
    import urllib.request

    public, private = host_addresses()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open("http://checkip.amazonaws.com", timeout=15) as response:
        mine = response.read().decode().strip()
    allow_from(22, mine)
    for remote in (public, private):
        if not remote:
            continue
        allow_from(3306, remote)
        allow_from(6379, remote)
    print("登录和数据端口已放行")


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "access":
        allow_deploy()
        return
    client = ecs_client()
    ensure_key(client)
    open_web_port()
    create(client)
    print("云主机创建已提交，等待变为 ACTIVE 后再上传应用")


if __name__ == "__main__":
    main()
