"""List Huawei DCS Redis flavors for provisioning."""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.services.huawei_cloud import REGION, _credentials, use_direct_connection


def main() -> None:
    use_direct_connection()
    from huaweicloudsdkcore.auth.credentials import BasicCredentials
    from huaweicloudsdkcore.region.region import Region
    from huaweicloudsdkdcs.v2 import DcsClient
    from huaweicloudsdkdcs.v2.model import ListFlavorsRequest

    ak, sk, project = _credentials()
    credentials = BasicCredentials(ak, sk, project)
    dcs = (
        DcsClient.new_builder()
        .with_credentials(credentials)
        .with_region(Region(REGION, f"https://dcs.{REGION}.myhuaweicloud.com"))
        .build()
    )

    tried = []
    for kwargs in (
        {"cache_mode": "single", "engine": "redis", "engine_version": "5.0", "capacity": "1"},
        {"cache_mode": "single", "engine": "Redis", "cpu_type": "x86_64"},
        {"engine": "redis"},
        {},
    ):
        try:
            resp = dcs.list_flavors(ListFlavorsRequest(**kwargs))
            flavors = getattr(resp, "flavors", None) or []
            print("OK", kwargs, "count", len(flavors))
            rows = []
            for raw in flavors:
                data = raw.to_dict() if hasattr(raw, "to_dict") else dict(raw)
                rows.append(
                    {
                        "spec_code": data.get("spec_code") or data.get("name"),
                        "capacity": data.get("capacity") or data.get("cache_size"),
                        "engine": data.get("engine"),
                        "engine_version": data.get("engine_version") or data.get("version"),
                        "cache_mode": data.get("cache_mode") or data.get("product_type"),
                        "cpu_type": data.get("cpu_type"),
                    }
                )
            # Prefer single-node small capacity
            rows.sort(
                key=lambda item: (
                    0 if str(item.get("cache_mode") or "").lower() in ("single", "ha") else 1,
                    float(item.get("capacity") or 99),
                    str(item.get("spec_code") or ""),
                )
            )
            print(json.dumps(rows[:40], ensure_ascii=False, indent=2))
            return
        except Exception as exc:  # noqa: BLE001
            tried.append(f"{kwargs}: {type(exc).__name__}: {exc}")

    print("ALL FAILED")
    for item in tried:
        print(item)


if __name__ == "__main__":
    main()
