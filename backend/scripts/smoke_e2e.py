"""端到端冒烟：读取 OpenAPI 清单，真实调用全部只读接口。

目标不是替代单元测试，而是确认界面依赖的接口在真实运行状态下可用，
并区分「真的缺陷」与「数据不足导致的业务性 4xx」。
"""
import json
import re
import sys
import uuid
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8011"
# 这些前缀会触发外部调用或有副作用，冒烟阶段跳过
SKIP_PREFIX = ("/api/integrations/test", "/api/eval/", "/api/cloud/", "/api/knowledge-base/probe")


def raw(method, path, body=None, token=None, timeout=60):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except Exception as exc:
        return 0, str(exc)[:200]


def main():
    tag = uuid.uuid4().hex[:8]
    _, body = raw(
        "POST",
        "/api/auth/register",
        {"username": f"smoke_{tag}", "password": "SmokeTest2026", "nickname": "冒烟同学"},
    )
    token = json.loads(body)["access_token"]

    _, body = raw(
        "POST",
        "/api/goals",
        {
            "exam_name": "冒烟测试 · 高等数学",
            "subject": "数学",
            "exam_date": "2026-12-31",
            "daily_minutes": 60,
        },
        token=token,
    )
    goal = json.loads(body)
    gid = goal["id"]

    # 先造出知识点，否则大量下游接口会因为没数据而返回业务 4xx
    raw(
        "POST",
        f"/api/goals/{gid}/materials/text",
        {
            "title": "极限与连续",
            "content": (
                "函数极限的定义：对任意 epsilon 存在 delta 使得当 0 小于 abs(x-x0) 小于 delta 时 "
                "abs(f(x)-A) 小于 epsilon。闭区间上连续函数具有有界性、最值性与介值性。"
                "可导必连续，连续不一定可导。等价无穷小替换只能用于乘除因子。"
            ),
        },
        token=token,
    )

    spec = json.loads(raw("GET", "/openapi.json")[1])
    paths = spec["paths"]

    def sample(name):
        return {"goal_id": gid, "kp_id": 1, "task_id": 1, "day_index": 1, "kind": "quote",
                "key": "hitokoto", "module": "coach", "prompt_id": "P00", "code": "OVERDUE",
                "mistake_id": 1, "probe_id": 1, "prediction_id": 1, "session_id": 1,
                "user_id": 1, "slug": "gaoshu", "buddy_id": 1, "class_id": 1}.get(name)

    ok, soft, hard = [], [], []
    for path, ops in sorted(paths.items()):
        if "get" not in ops:
            continue
        if path.startswith(SKIP_PREFIX) or path == "/openapi.json":
            continue
        params = {p["name"]: p for p in ops["get"].get("parameters", [])}
        filled, missing = {}, []
        for name in re.findall(r"\{(\w+)\}", path):
            val = sample(name)
            if val is None:
                missing.append(name)
            else:
                filled[name] = val
        if missing:
            continue
        url = path
        for name, val in filled.items():
            url = url.replace("{" + name + "}", urllib.parse.quote(str(val)))
        status, body = raw("GET", url, token=token)
        rec = (url, status, body[:160].replace("\n", " "))
        if status in (200, 204):
            ok.append(rec)
        elif status in (400, 404, 409, 422):
            soft.append(rec)
        else:
            hard.append(rec)

    print(f"只读接口：{len(ok)} 正常 / {len(soft)} 业务性拒绝 / {len(hard)} 异常")
    if hard:
        print("\n== 异常（需要修）==")
        for url, status, body in hard:
            print(f"  [{status}] {url}\n        {body}")
    print("\n== 业务性拒绝（多为数据不足）==")
    for url, status, body in soft:
        print(f"  [{status}] {url} -> {body}")

    # 关键写路径
    print("\n== 写路径 ==")
    writes = [
        ("POST", f"/api/goals/{gid}/quiz/generate", {"count": 3}),
        ("POST", f"/api/goals/{gid}/replan", {"reason": "冒烟测试重排"}),
        ("POST", f"/api/goals/{gid}/daily-review", {}),
        ("POST", f"/api/goals/{gid}/fatigue", {}),
        ("POST", f"/api/goals/{gid}/cognitive-load", {}),
        ("POST", f"/api/goals/{gid}/auto-adjust", {}),
        ("POST", f"/api/psychology/assess", {"scale": "phq9", "answers": [0] * 9}),
        ("POST", f"/api/goals/{gid}/mistakes", {"question": "求 lim x->0 sin x / x", "user_answer": "0", "correct_answer": "1"}),
    ]
    for method, path, body in writes:
        status, resp = raw(method, path, body, token=token)
        mark = "OK  " if status in (200, 201, 204) else ("SOFT" if status in (400, 409, 422) else "FAIL")
        print(f"  [{mark}] {status} {path} {'' if mark == 'OK  ' else resp[:140]}")

    return 0 if not hard else 2


if __name__ == "__main__":
    sys.exit(main())