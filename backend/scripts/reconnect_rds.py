"""给现有 RDS 重新绑定公网 EIP，放行本机 3306，并写回 RDS_HOST。

前置：backend/.env.cloud 需含
  HUAWEICLOUD_SDK_AK / HUAWEICLOUD_SDK_SK / CLOUD_PROJECT_ID
  CLOUD_SECURITY_GROUP_ID
  RDS_INSTANCE_ID（或 RDS_NAME=xueji-mysql）
  RDS_PASSWORD

用法：
  python scripts/reconnect_rds.py
"""

from __future__ import annotations

import importlib.util
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.services.huawei_cloud import REGION, use_direct_connection, _dump  # noqa: E402

use_direct_connection()

spec = importlib.util.spec_from_file_location("bring_up", ROOT / "scripts" / "bring_up_rds.py")
bring = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bring)
provision = bring.provision


def find_instance(rds):
    from huaweicloudsdkrds.v3.model import ListInstancesRequest

    want_id = (provision.env("RDS_INSTANCE_ID") or "").strip()
    want_name = (provision.env("RDS_NAME", "xueji-mysql") or "xueji-mysql").strip()
    resp = rds.list_instances(ListInstancesRequest())
    items = getattr(resp, "instances", None) or []
    picked = None
    for raw in items:
        data = _dump(raw)
        if want_id and data.get("id") == want_id:
            picked = data
            break
        if data.get("name") == want_name:
            picked = data
    if not picked and items:
        picked = _dump(items[0])
    if not picked:
        raise SystemExit("账号下没有可用的 RDS 实例，请先创建或检查区域")
    return picked


def wait_public(rds, instance_id: str, timeout: int = 300) -> str:
    from huaweicloudsdkrds.v3.model import ListInstancesRequest

    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = rds.list_instances(ListInstancesRequest())
        for raw in getattr(resp, "instances", None) or []:
            data = _dump(raw)
            if data.get("id") != instance_id:
                continue
            pubs = data.get("public_ips") or []
            if pubs:
                return str(pubs[0])
            print(f"等待公网 IP… status={data.get('status')}")
        time.sleep(8)
    raise SystemExit("绑定公网超时，请到控制台确认 EIP 是否已挂到 RDS")


def main() -> int:
    missing = [
        k
        for k in (
            "HUAWEICLOUD_SDK_AK",
            "HUAWEICLOUD_SDK_SK",
            "CLOUD_PROJECT_ID",
            "CLOUD_SECURITY_GROUP_ID",
            "RDS_PASSWORD",
        )
        if not provision.env(k)
    ]
    if missing:
        print("缺少配置：" + ", ".join(missing))
        print("请写入 backend/.env.cloud 后重跑：python scripts/reconnect_rds.py")
        return 2

    rds, _ = provision.clients()
    data = find_instance(rds)
    instance_id = data["id"]
    name = data.get("name") or ""
    status = data.get("status") or ""
    pubs = data.get("public_ips") or []
    privs = data.get("private_ips") or []
    print(f"实例 {name} ({instance_id}) status={status}")
    print(f"当前公网={pubs or '无'} 内网={privs or '无'}")

    if pubs:
        address = str(pubs[0])
        print(f"已有公网 IP：{address}")
    else:
        address, eip_id = bring.create_eip()
        bring.attach_eip(instance_id, address, eip_id)
        address = wait_public(rds, instance_id)

    mine = bring.public_ip()
    try:
        bring.allow_mysql(mine)
    except Exception as exc:
        text = f"{type(exc).__name__}: {exc}"
        if "already exists" in text.lower() or "冲突" in text or "Security group rule" in text:
            print("安全组里已有相同的 3306 规则")
        else:
            print("安全组放行失败：" + text.replace("\n", " ")[:200])
            return 1

    bring.create_database(address)
    # 本机开发走公网 RDS_HOST；内网地址只记 RDS_PRIVATE_IP，避免抢占连接。
    bring.merge_env(
        {
            "RDS_HOST": address,
            "RDS_PRIVATE_IP": str(privs[0]) if privs else "",
            "RDS_PORT": provision.env("RDS_PORT", "3306") or "3306",
            "RDS_USER": provision.env("RDS_USER", "root") or "root",
            "RDS_INSTANCE_ID": instance_id,
            "RDS_NAME": name or (provision.env("RDS_NAME", "xueji-mysql") or "xueji-mysql"),
            "RDS_DATABASE": provision.env("RDS_DATABASE", "xueji") or "xueji",
        }
    )
    print(f"已接通：RDS_HOST={address}（本机出口 {mine}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
