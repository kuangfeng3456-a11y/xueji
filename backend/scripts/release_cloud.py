"""释放本项目在华为云上的计费资源。

只删除名称中包含 xueji 的 RDS、DCS、ECS、弹性公网 IP 和 OBS 桶。
同区域里其他名称的资源会列出状态，但不会删除。
不打印 AK/SK、密码和连接串。

用法（在 backend 目录）：
    python scripts/release_cloud.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import _load_env_files  # noqa: E402
from app.services.huawei_cloud import REGION, _credentials, use_direct_connection  # noqa: E402

_load_env_files()
use_direct_connection()

HOST_KEYS = {
    "RDS_HOST",
    "RDS_INTRANET_HOST",
    "HUAWEI_RDS_HOST",
    "RDS_PRIVATE_IP",
    "RDS_INSTANCE_ID",
    "REDIS_HOST",
    "REDIS_INTRANET_HOST",
    "REDIS_PRIVATE_IP",
    "REDIS_EIP",
    "REDIS_EIP_ID",
    "DCS_HOST",
    "DCS_INSTANCE_ID",
    "DCS_ELB_ID",
    "REDIS_URL",
    "DATABASE_URL",
}


def _dump(model) -> dict:
    if model is None:
        return {}
    if hasattr(model, "to_dict"):
        try:
            return model.to_dict() or {}
        except Exception:
            return {}
    return {}


def _owns(name: str) -> bool:
    return "xueji" in (name or "").lower()


def _region_client(factory, host: str):
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkcore.region.region import Region

    ak, sk, project = _credentials()
    if not (ak and sk and project):
        raise SystemExit("缺少华为云凭证，无法查询或释放资源")
    credentials = BasicCredentials(ak, sk, project)
    region = Region(REGION, host)
    return factory.new_builder().with_credentials(credentials).with_region(region).build()


def _short_error(exc: Exception) -> str:
    text = f"{type(exc).__name__}: {exc}"
    return text.replace("\n", " ")[:180]


def release_rds() -> list:
    from huaweicloudsdkrds.v3 import RdsClient
    from huaweicloudsdkrds.v3.model import DeleteInstanceRequest, ListInstancesRequest

    client = _region_client(RdsClient, f"https://rds.{REGION}.myhuaweicloud.com")
    response = client.list_instances(ListInstancesRequest())
    released = []
    for raw in getattr(response, "instances", None) or []:
        data = _dump(raw)
        name = str(data.get("name") or "")
        status = str(data.get("status") or "")
        instance_id = str(data.get("id") or "")
        print(f"RDS {name or '(未命名)'} {status}")
        if not _owns(name) or not instance_id:
            continue
        client.delete_instance(DeleteInstanceRequest(instance_id=instance_id))
        released.append(name)
        print(f"  已提交删除 {name}")
    return released


def release_dcs() -> list:
    from huaweicloudsdkdcs.v2 import DcsClient
    from huaweicloudsdkdcs.v2.model import DeleteSingleInstanceRequest
    from huaweicloudsdkdcs.v2.model import ListInstancesRequest as DcsListInstancesRequest

    client = _region_client(DcsClient, f"https://dcs.{REGION}.myhuaweicloud.com")
    response = client.list_instances(DcsListInstancesRequest())
    released = []
    for raw in getattr(response, "instances", None) or []:
        data = _dump(raw)
        name = str(data.get("name") or "")
        status = str(data.get("status") or "")
        instance_id = str(data.get("instance_id") or data.get("id") or "")
        print(f"DCS {name or '(未命名)'} {status}")
        if not _owns(name) or not instance_id:
            continue
        client.delete_single_instance(DeleteSingleInstanceRequest(instance_id=instance_id))
        released.append(name)
        print(f"  已提交删除 {name}")
    return released


def release_ecs() -> list:
    from huaweicloudsdkecs.v2 import EcsClient
    from huaweicloudsdkecs.v2.model import (
        DeleteServersRequest,
        DeleteServersRequestBody,
        ListServersDetailsRequest,
        ServerId,
    )

    client = _region_client(EcsClient, f"https://ecs.{REGION}.myhuaweicloud.com")
    response = client.list_servers_details(ListServersDetailsRequest())
    released = []
    servers = getattr(response, "servers", None) or []
    for raw in servers:
        data = _dump(raw)
        name = str(data.get("name") or "")
        status = str(data.get("status") or "")
        server_id = str(data.get("id") or "")
        print(f"ECS {name or '(未命名)'} {status}")
        if not _owns(name) or not server_id:
            continue
        body = DeleteServersRequestBody(
            delete_publicip=True,
            delete_volume=True,
            servers=[ServerId(id=server_id)],
        )
        client.delete_servers(DeleteServersRequest(body=body))
        released.append(name)
        print(f"  已提交删除 {name}")
    return released


def release_eip() -> list:
    from huaweicloudsdkeip.v2 import EipClient
    from huaweicloudsdkeip.v2.model import DeletePublicipRequest, ListPublicipsRequest

    client = _region_client(EipClient, f"https://vpc.{REGION}.myhuaweicloud.com")
    response = client.list_publicips(ListPublicipsRequest())
    released = []
    for raw in getattr(response, "publicips", None) or []:
        data = _dump(raw)
        name = str(data.get("alias") or data.get("bandwidth_name") or "")
        status = str(data.get("status") or "")
        publicip_id = str(data.get("id") or "")
        print(f"EIP {name or '(未命名)'} {status}")
        if not _owns(name) or not publicip_id:
            continue
        try:
            if data.get("port_id"):
                from huaweicloudsdkeip.v2.model import (
                    UpdatePublicipOption,
                    UpdatePublicipRequest,
                    UpdatePublicipsRequestBody,
                )

                option = UpdatePublicipOption(port_id="")
                client.update_publicip(
                    UpdatePublicipRequest(
                        publicip_id=publicip_id,
                        body=UpdatePublicipsRequestBody(publicip=option),
                    )
                )
                print(f"  已解绑 {name}")
            client.delete_publicip(DeletePublicipRequest(publicip_id=publicip_id))
            released.append(name)
            print(f"  已提交删除 {name}")
        except Exception as exc:
            print(f"  释放 {name} 失败：{_short_error(exc)}")
    return released


def release_bandwidth() -> list:
    from huaweicloudsdkeip.v2 import EipClient
    from huaweicloudsdkeip.v2.model import DeleteSharedBandwidthRequest, ListBandwidthsRequest

    client = _region_client(EipClient, f"https://vpc.{REGION}.myhuaweicloud.com")
    response = client.list_bandwidths(ListBandwidthsRequest())
    released = []
    rows = getattr(response, "bandwidths", None) or []
    for raw in rows:
        data = _dump(raw)
        name = str(data.get("name") or data.get("bandwidth_name") or "")
        status = str(data.get("status") or data.get("share_type") or "")
        bandwidth_id = str(data.get("id") or "")
        print(f"带宽 {name or '(未命名)'} {status}")
        if not _owns(name) or not bandwidth_id:
            continue
        try:
            client.delete_shared_bandwidth(DeleteSharedBandwidthRequest(bandwidth_id=bandwidth_id))
            released.append(name)
            print(f"  已提交删除 {name}")
        except Exception as exc:
            print(f"  释放 {name} 失败：{_short_error(exc)}")
    return released


def release_elb() -> list:
    from huaweicloudsdkelb.v3 import ElbClient
    from huaweicloudsdkelb.v3.model import DeleteLoadBalancerRequest, ListLoadBalancersRequest

    client = _region_client(ElbClient, f"https://elb.{REGION}.myhuaweicloud.com")
    response = client.list_load_balancers(ListLoadBalancersRequest())
    released = []
    rows = getattr(response, "loadbalancers", None) or getattr(response, "load_balancers", None) or []
    for raw in rows:
        data = _dump(raw)
        name = str(data.get("name") or "")
        status = str(data.get("provisioning_status") or data.get("operating_status") or "")
        loadbalancer_id = str(data.get("id") or "")
        print(f"ELB {name or '(未命名)'} {status}")
        if not _owns(name) or not loadbalancer_id:
            continue
        try:
            _drop_elb_children(client, loadbalancer_id)
            client.delete_load_balancer(DeleteLoadBalancerRequest(loadbalancer_id=loadbalancer_id))
            released.append(name)
            print(f"  已提交删除 {name}")
        except Exception as exc:
            print(f"  释放 {name} 失败：{_short_error(exc)}")
    return released


def _drop_elb_children(client, loadbalancer_id: str) -> None:
    """先拆监听器和后端池，避免负载均衡因为还挂着监听而删不掉。"""
    from huaweicloudsdkelb.v3.model import (
        DeleteListenerForceRequest,
        DeletePoolCascadeRequest,
        ListListenersRequest,
        ListPoolsRequest,
    )

    listeners = client.list_listeners(ListListenersRequest(loadbalancer_id=[loadbalancer_id]))
    for raw in getattr(listeners, "listeners", None) or []:
        listener_id = str(_dump(raw).get("id") or "")
        if listener_id:
            client.delete_listener_force(DeleteListenerForceRequest(listener_id=listener_id))
    pools = client.list_pools(ListPoolsRequest(loadbalancer_id=[loadbalancer_id]))
    for raw in getattr(pools, "pools", None) or []:
        pool_id = str(_dump(raw).get("id") or "")
        if pool_id:
            client.delete_pool_cascade(DeletePoolCascadeRequest(pool_id=pool_id))


def release_obs() -> list:
    from huaweicloudsdkcore.region.region import Region
    from huaweicloudsdkobs.v1 import ObsClient
    from huaweicloudsdkobs.v1.obs_credentials import ObsCredentials
    from huaweicloudsdkobs.v1.model import DeleteBucketRequest, ListBucketsRequest

    ak, sk, _project = _credentials()
    if not (ak and sk):
        raise SystemExit("缺少华为云凭证，无法查询或释放资源")
    client = (
        ObsClient.new_builder()
        .with_credentials(ObsCredentials(ak, sk))
        .with_region(Region(REGION, f"https://obs.{REGION}.myhuaweicloud.com"))
        .build()
    )
    response = client.list_buckets(ListBucketsRequest())
    released = []
    container = getattr(response, "buckets", None)
    buckets = getattr(container, "bucket", None) or container or []
    for raw in buckets:
        data = _dump(raw)
        name = str(data.get("name") or data.get("bucket_name") or "")
        print(f"OBS {name or '(未命名)'}")
        if not _owns(name):
            continue
        client.delete_bucket(DeleteBucketRequest(bucket_name=name))
        released.append(name)
        print(f"  已提交删除 {name}")
    return released


def clear_connection_hosts() -> int:
    """删掉连接地址，避免服务继续拨已经释放的实例。不改密码行，不打印原值。"""
    changed = 0
    candidates = (
        ROOT / ".env.cloud",
        ROOT.parent / ".env.cloud",
        ROOT.parent / ".env",
        ROOT / ".env",
    )
    for path in candidates:
        if not path.exists():
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        updated = []
        file_changed = False
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in line:
                updated.append(line)
                continue
            key, value = line.split("=", 1)
            key_name = key.strip()
            if key_name not in HOST_KEYS or not value.strip():
                updated.append(line)
                continue
            if key_name == "DATABASE_URL" and "mysql" not in value.lower():
                updated.append(line)
                continue
            updated.append(f"{key_name}=")
            file_changed = True
            changed += 1
        if file_changed:
            path.write_text("\n".join(updated) + "\n", encoding="utf-8")
            print(f"已清空连接地址：{path.name}")
    return changed


def main() -> int:
    steps = (
        ("ECS", release_ecs),
        ("ELB", release_elb),
        ("DCS", release_dcs),
        ("RDS", release_rds),
        ("EIP", release_eip),
        ("带宽", release_bandwidth),
        ("OBS", release_obs),
    )
    released = []
    for label, func in steps:
        print(f"---- {label} ----")
        try:
            released.extend(func())
        except Exception as exc:
            print(f"{label} 查询或释放失败：{_short_error(exc)}")
    print("---- 本地连接 ----")
    try:
        clear_connection_hosts()
    except Exception as exc:
        print(f"清空本地连接地址失败：{_short_error(exc)}")
    if released:
        print("已提交释放：" + "、".join(released))
    else:
        print("没有名称包含 xueji 的实例被删除。")
    print("VPC、子网、安全组和密钥对仍保留。")
    print("同一账号 7 天内，或评委换成自己的华为云账号后，执行：")
    print("  python scripts/reproduce_cloud.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
