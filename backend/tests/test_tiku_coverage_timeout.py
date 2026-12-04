"""题库不可达时，覆盖统计必须快速降级，不能拖死目录页。"""

import asyncio
import time

from app.services import tiku_bank


def test_coverage_fail_fast_when_adapter_unreachable(monkeypatch):
    monkeypatch.setattr(tiku_bank, "configured", lambda: True)

    class SlowClient:
        async def health(self):
            await asyncio.sleep(10)
            return {"status": "ok"}

        async def count_by_course(self, course):
            return 1

    monkeypatch.setattr(tiku_bank, "get_client", lambda: SlowClient())
    started = time.perf_counter()
    report = asyncio.run(tiku_bank.coverage(["极限", "定积分"]))
    elapsed = time.perf_counter() - started
    assert report["status"] == "unreachable"
    assert report["points"] == {}
    assert elapsed < 4.0
