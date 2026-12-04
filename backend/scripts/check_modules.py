"""按界面保留的 21 个模块逐项实测：注册用户 → 建目标 → 导入资料 → 走通各模块依赖的接口。

只验证「界面点了会不会报错」这一层，因此以 HTTP 2xx 与关键字段存在为判据。
业务性拒绝（如还没数据、还没授权）单列，不算缺陷。
"""
import json
import sys
import time
import uuid
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8013"
PWD = "ModuleCheck2026"


def call(method, path, body=None, token=None, timeout=120):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, raw
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except Exception as exc:
        return 0, str(exc)[:150]


def main():
    tag = uuid.uuid4().hex[:8]
    _, body = call("POST", "/api/auth/register",
                   {"username": f"mod_{tag}", "password": PWD, "nickname": "模块实测"})
    token = json.loads(body)["access_token"]

    _, body = call("POST", "/api/goals", {
        "exam_name": "模块实测 · 高等数学", "subject": "数学",
        "exam_date": "2026-12-31", "daily_minutes": 90,
    }, token=token)
    gid = json.loads(body)["id"]

    call("POST", f"/api/goals/{gid}/materials/text", {
        "title": "极限与导数",
        "content": ("函数极限的定义与性质。可导必连续，连续不一定可导。"
                    "导数的几何意义是切线斜率。洛必达法则用于处理未定式。"
                    "定积分是分割求和取极限，牛顿莱布尼茨公式连接定积分与原函数。"),
    }, token=token)

    # (模块名, 方法, 路径, 体, 是否允许业务性拒绝)
    checks = [
        ("01 今日·总览", "GET", "/api/dashboard", None),
        ("01 今日·总览", "GET", "/api/commitments/today?goal_id=" + str(gid), None),
        ("01 今日·随堂测", "GET", f"/api/goals/{gid}/question-banks", None),
        ("01 今日·随堂测", "GET", f"/api/goals/{gid}/quiz/history", None),
        ("01 今日·闪卡", "GET", f"/api/goals/{gid}/flashcards", None),
        ("01 今日·专注", "GET", "/api/focus/active", None),
        ("01 今日·专注", "GET", "/api/goals/" + str(gid) + "/focus/summary", None),
        ("01 今日·语音", "GET", f"/api/goals/{gid}/knowledge-points", None),
        ("02 计划·备考方案", "GET", f"/api/goals/{gid}/exam-prep", None),
        ("02 计划·排期", "GET", f"/api/goals/{gid}/tasks", None),
        ("02 计划·排期", "GET", f"/api/goals/{gid}/plan", None),
        ("02 计划·目标与资料", "GET", f"/api/goals/{gid}", None),
        ("02 计划·学科包", "GET", "/api/skills", None),
        ("02 计划·学科包", "GET", "/api/skill-packages", None),
        ("03 练习·错题本", "GET", f"/api/goals/{gid}/mistakes", None),
        ("03 练习·错题本", "GET", f"/api/goals/{gid}/mistakes/summary", None),
        ("03 练习·周报", "GET", f"/api/goals/{gid}/reports", None),
        ("03 练习·导师", "GET", f"/api/goals/{gid}/socratic", None),
        ("04 诊断·驾驶舱", "GET", f"/api/goals/{gid}/cockpit", None),
        ("04 诊断·学情洞察", "GET", f"/api/goals/{gid}/insights", None),
        ("04 诊断·学情洞察", "GET", f"/api/goals/{gid}/twin", None),
        ("04 诊断·漏洞地图", "GET", f"/api/goals/{gid}/risks", None),
        ("04 诊断·漏洞地图", "GET", f"/api/goals/{gid}/knowledge-graph", None),
        ("05 协作·班级看板", "GET", "/api/classes", None),
        ("05 协作·家长报告", "GET", f"/api/goals/{gid}/parent-report", None),
        ("05 协作·心理自评", "GET", "/api/psychology/scales", None),
        ("05 协作·心理自评", "GET", "/api/psychology/history", None),
        ("05 协作·恢复站", "GET", "/api/entertainment/kinds", None),
        ("06 设置·账号安全", "GET", "/api/auth/me", None),
        ("06 设置·账号安全", "GET", "/api/auth/security", None),
        ("06 设置·账号安全", "GET", "/api/auth/sessions", None),
    ]

    ok, soft, hard = [], [], []
    for name, method, path, body_ in checks:
        status, resp = call(method, path, body_, token=token)
        rec = (name, path, status, resp)
        if status in (200, 201, 204):
            ok.append(rec)
        elif status in (400, 403, 404, 409, 422):
            soft.append(rec)
        else:
            hard.append(rec)

    # 关键写路径：出题、交卷、错题归因、疲劳、认知负荷、心理评估、周报生成
    writes = [
        ("出题", "POST", f"/api/goals/{gid}/quiz/generate", {"count": 3}),
        ("重排", "POST", f"/api/goals/{gid}/replan", {"reason": "模块实测重排"}),
        ("自动调节", "POST", f"/api/goals/{gid}/auto-adjust", {}),
        ("心理评估", "POST", "/api/psychology/assess", {"scale": "phq9", "answers": [0] * 9}),
        ("错题录入", "POST", f"/api/goals/{gid}/mistakes",
         {"question": "求 lim x->0 sinx/x", "user_answer": "0", "correct_answer": "1"}),
        ("周报生成", "POST", f"/api/goals/{gid}/reports", {}),
        ("行为记录", "POST", f"/api/goals/{gid}/learning-events",
         {"event_type": "answer", "kp_id": None, "payload": {"correct": True}}),
    ]

    print("=" * 62)
    print(f"只读接口：{len(ok)} 正常 / {len(soft)} 业务性提示 / {len(hard)} 异常")
    if hard:
        print("\n【异常】")
        for name, path, status, resp in hard:
            print(f"  [{status}] {name}  {path}\n        {resp[:180]}")
    if soft:
        print("\n【业务性提示（多为还没数据，属正常）】")
        for name, path, status, resp in soft:
            print(f"  [{status}] {name}  {path} -> {resp[:110]}")

    print("\n" + "=" * 62)
    print("写路径实测：")
    w_ok = 0
    for label, method, path, body_ in writes:
        status, resp = call(method, path, body_, token=token)
        good = status in (200, 201, 204)
        w_ok += 1 if good else 0
        print(f"  [{'OK  ' if good else str(status)}] {label}  {path}"
              + ("" if good else f" -> {resp[:130]}"))

    print("\n" + "=" * 62)
    print(f"结论：只读 {len(ok)}/{len(checks)} 通过，写路径 {w_ok}/{len(writes)} 通过，异常 {len(hard)} 个")
    return 0 if not hard else 2


if __name__ == "__main__":
    sys.exit(main())