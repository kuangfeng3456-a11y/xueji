"""Discover CLOUD_PROJECT_ID / VPC / subnet / SG from AK/SK; never print secrets."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import _load_env_files  # noqa: E402
from app.services.huawei_cloud import REGION, use_direct_connection, _dump  # noqa: E402

_load_env_files()
use_direct_connection()

spec = importlib.util.spec_from_file_location("bring_up", ROOT / "scripts" / "bring_up_rds.py")
bring = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bring)
provision = bring.provision


def merge(values: dict) -> None:
    bring.merge_env(values)


def discover_project() -> str:
    import os
    existing = (os.getenv("CLOUD_PROJECT_ID") or "").strip()
    if existing:
        print("CLOUD_PROJECT_ID already set")
        return existing

    from huaweicloudsdkcore.auth.credentials import GlobalCredentials
    from huaweicloudsdkiam.v3 import IamClient
    from huaweicloudsdkiam.v3.model import KeystoneListProjectsRequest
    from huaweicloudsdkiam.v3.region.iam_region import IamRegion

    ak = provision.need("HUAWEICLOUD_SDK_AK")
    sk = provision.need("HUAWEICLOUD_SDK_SK")
    client = (
        IamClient.new_builder()
        .with_credentials(GlobalCredentials(ak, sk))
        .with_region(IamRegion.value_of("cn-north-4"))
        .build()
    )
    resp = client.keystone_list_projects(KeystoneListProjectsRequest())
    projects = getattr(resp, "projects", None) or []
    region = provision.env("CLOUD_REGION", REGION) or REGION
    picked = None
    for p in projects:
        data = _dump(p)
        name = str(data.get("name") or "")
        pid = str(data.get("id") or "")
        print(f"project name={name} id_len={len(pid)}")
        if name == region:
            picked = pid
    if not picked:
        for p in projects:
            data = _dump(p)
            if str(data.get("name") or "") not in ("", "MOS"):
                picked = str(data.get("id") or "")
                if picked:
                    print(f"fallback project name={data.get('name')}")
                    break
    if not picked:
        raise SystemExit("无法从 IAM 解析 CLOUD_PROJECT_ID")
    merge({"CLOUD_PROJECT_ID": picked})
    print(f"CLOUD_PROJECT_ID set len={len(picked)}")
    return picked


def discover_network_from_rds() -> dict:
    from huaweicloudsdkrds.v3.model import ListInstancesRequest

    rds, _ = provision.clients()
    want_id = (provision.env("RDS_INSTANCE_ID") or "").strip()
    want_name = (provision.env("RDS_NAME", "xueji-mysql") or "xueji-mysql").strip()
    resp = rds.list_instances(ListInstancesRequest())
    items = getattr(resp, "instances", None) or []
    print(f"RDS count={len(items)}")
    picked = None
    for raw in items:
        data = _dump(raw)
        print(
            f"  name={data.get('name')} status={data.get('status')} "
            f"pub={len(data.get('public_ips') or [])} priv={len(data.get('private_ips') or [])}"
        )
        if want_id and data.get("id") == want_id:
            picked = data
            break
        if data.get("name") == want_name:
            picked = data
    if not picked and items:
        picked = _dump(items[0])
    if not picked:
        raise SystemExit("账号下没有 RDS 实例")
    out = {
        "RDS_INSTANCE_ID": str(picked.get("id") or ""),
        "RDS_NAME": str(picked.get("name") or want_name),
    }
    vpc = picked.get("vpc_id") or ""
    subnet = picked.get("subnet_id") or ""
    sg = picked.get("security_group_id") or ""
    if vpc:
        out["CLOUD_VPC_ID"] = str(vpc)
    if subnet:
        out["CLOUD_SUBNET_ID"] = str(subnet)
    if sg:
        out["CLOUD_SECURITY_GROUP_ID"] = str(sg)
    pubs = picked.get("public_ips") or []
    privs = picked.get("private_ips") or []
    if pubs:
        out["RDS_HOST"] = str(pubs[0])
    if privs:
        out["RDS_INTRANET_HOST"] = str(privs[0])
    merge(out)
    print(
        "network "
        f"vpc={'set' if vpc else 'missing'} "
        f"subnet={'set' if subnet else 'missing'} "
        f"sg={'set' if sg else 'missing'} "
        f"public={bool(pubs)} private={bool(privs)}"
    )
    return picked


def main() -> int:
    discover_project()
    # reload env after project write
    import os
    from pathlib import Path as P

    for line in (ROOT / ".env.cloud").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.strip().startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ[k.strip()] = v.strip().strip('"').strip("'")
    discover_network_from_rds()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
