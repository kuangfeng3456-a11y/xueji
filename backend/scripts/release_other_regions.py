"""释放「非本线路」区域里名称含 xueji 的计费资源，保留 cn-north-4。

本线路默认：CLOUD_REGION 或 cn-north-4。
会扫常见国内区域的 RDS / DCS / ECS / EIP。
不打印 AK/SK、密码。

用法（backend 目录）：
    python scripts/release_other_regions.py
    python scripts/release_other_regions.py --keep cn-north-4
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import _load_env_files  # noqa: E402
from app.services.huawei_cloud import _credentials, use_direct_connection  # noqa: E402

_load_env_files()
use_direct_connection()

# 常见国内/港澳区域；本线路会从列表里剔除
SCAN_REGIONS = [
    "cn-north-1",
    "cn-north-4",
    "cn-east-2",
    "cn-east-3",
    "cn-south-1",
    "cn-southwest-2",
    "ap-southeast-1",  # 香港
    "cn-north-9",
    "cn-east-5",
]


def _owns(name: str) -> bool:
    return "xueji" in (name or "").lower()


def _dump(model) -> dict:
    if model is None:
        return {}
    if hasattr(model, "to_dict"):
        try:
            return model.to_dict() or {}
        except Exception:
            return {}
    return {}


def _client(factory, region: str, host: str):
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkcore.region.region import Region

    ak, sk, project = _credentials()
    if not (ak and sk and project):
        raise SystemExit("缺少 HUAWEICLOUD_SDK_AK / SK / CLOUD_PROJECT_ID，无法跨区域释放")
    # 注意：跨区域需要对应区域的 project_id；若同账号多项目，当前凭证 project
    # 只覆盖一个区域时，其他区域会报 project 不匹配——脚本会跳过并打印原因。
    credentials = BasicCredentials(ak, sk, project)
    return (
        factory.new_builder()
        .with_credentials(credentials)
        .with_region(Region(region, host))
        .build()
    )


def _short(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}".replace("\n", " ")[:160]


def release_rds(region: str) -> list:
    from huaweicloudsdkrds.v3 import RdsClient
    from huaweicloudsdkrds.v3.model import DeleteInstanceRequest, ListInstancesRequest

    client = _client(RdsClient, region, f"https://rds.{region}.myhuaweicloud.com")
    resp = client.list_instances(ListInstancesRequest())
    out = []
    for raw in getattr(resp, "instances", None) or []:
        data = _dump(raw)
        name = str(data.get("name") or "")
        iid = str(data.get("id") or "")
        print(f"  [{region}] RDS {name or '(未命名)'} {data.get('status')}")
        if _owns(name) and iid:
            client.delete_instance(DeleteInstanceRequest(instance_id=iid))
            out.append(name)
            print(f"    已提交删除 {name}")
    return out


def release_dcs(region: str) -> list:
    from huaweicloudsdkdcs.v2 import DcsClient
    from huaweicloudsdkdcs.v2.model import DeleteSingleInstanceRequest
    from huaweicloudsdkdcs.v2.model import ListInstancesRequest as DcsList

    client = _client(DcsClient, region, f"https://dcs.{region}.myhuaweicloud.com")
    resp = client.list_instances(DcsList())
    out = []
    for raw in getattr(resp, "instances", None) or []:
        data = _dump(raw)
        name = str(data.get("name") or "")
        iid = str(data.get("instance_id") or data.get("id") or "")
        print(f"  [{region}] DCS {name or '(未命名)'} {data.get('status')}")
        if _owns(name) and iid:
            client.delete_single_instance(DeleteSingleInstanceRequest(instance_id=iid))
            out.append(name)
            print(f"    已提交删除 {name}")
    return out


def release_eip(region: str) -> list:
    from huaweicloudsdkeip.v2 import EipClient
    from huaweicloudsdkeip.v2.model import DeletePublicipRequest, ListPublicipsRequest

    client = _client(EipClient, region, f"https://vpc.{region}.myhuaweicloud.com")
    resp = client.list_publicips(ListPublicipsRequest())
    out = []
    for raw in getattr(resp, "publicips", None) or []:
        data = _dump(raw)
        name = str(data.get("alias") or data.get("bandwidth_name") or "")
        pid = str(data.get("id") or "")
        addr = str(data.get("public_ip_address") or "")
        print(f"  [{region}] EIP {name or addr or '(未命名)'} {data.get('status')}")
        if _owns(name) and pid:
            client.delete_publicip(DeletePublicipRequest(publicip_id=pid))
            out.append(name or addr)
            print(f"    已提交删除 {name or addr}")
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", default="", help="保留的本线路区域，默认 CLOUD_REGION 或 cn-north-4")
    args = parser.parse_args()
    import os

    keep = (args.keep or os.getenv("CLOUD_REGION") or "cn-north-4").strip()
    regions = [r for r in SCAN_REGIONS if r != keep]
    print(f"本线路保留：{keep}")
    print(f"将扫描并释放其他区域 xueji 资源：{', '.join(regions)}")

    total = []
    for region in regions:
        print(f"\n== {region} ==")
        for fn in (release_rds, release_dcs, release_eip):
            try:
                total.extend(fn(region))
            except Exception as exc:
                print(f"  [{region}] {fn.__name__} 跳过：{_short(exc)}")
    print(f"\n其他线路已提交删除 {len(total)} 项：{total or '无'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
