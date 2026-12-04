"""针对两处修复的回归验证。

1. 任务删除后残留三档变体（脏数据）时，重新生成计划不再 503；
2. 题库覆盖度探测由串行改并发，question-banks 接口不再长时间转圈。
"""
import json
import os
import sys
import time
import uuid
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database import engine
from app.models import Goal, KnowledgePoint, Task, TaskVariant, User

BASE = "http://127.0.0.1:8011"
PWD = "Regression2026"


def call(method, path, body=None, token=None, timeout=120):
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


def main() -> int:
    tag = uuid.uuid4().hex[:8]
    username = f"reg_{tag}"
    _, body = call(
        "POST",
        "/api/auth/register",
        {"username": username, "password": PWD, "nickname": "回归同学"},
    )
    token = json.loads(body)["access_token"]

    _, body = call("GET", "/api/auth/me", token=token)
    user_id = json.loads(body)["id"]

    _, body = call(
        "POST",
        "/api/goals",
        {
            "exam_name": "回归测试 · 线性代数",
            "subject": "数学",
            "exam_date": "2026-12-31",
            "daily_minutes": 60,
        },
        token=token,
    )
    gid = json.loads(body)["id"]

    _, body = call(
        "POST",
        f"/api/goals/{gid}/materials/text",
        {
            "title": "矩阵与行列式",
            "content": (
                "行列式按行展开满足代数余子式线性组合。矩阵可逆的充要条件是行列式不为零。"
                "初等行变换不改变矩阵的秩。特征值之和等于迹，特征值之积等于行列式。"
                "实对称矩阵必可对角化，不同特征值对应的特征向量正交。"
            ),
        },
        token=token,
    )

    print("== 回归 1：脏数据下重新生成计划 ==")
    # 先正常生成一次计划
    status, _ = call("POST", f"/api/goals/{gid}/plan", {"days": 3}, token=token)
    print(f"  生成计划 HTTP {status}")

    # 人为制造脏数据：用原生 SQL 删掉任务但保留三档变体，复现历史遗留状态
    # （ORM 已加级联，正常删除不会留残留，必须绕开 ORM 才能复现旧库情形）
    with engine.begin() as conn:
        rows = conn.execute(text("SELECT id FROM tasks WHERE goal_id = :g"), {"g": gid}).fetchall()
        task_ids = [r[0] for r in rows]
        conn.execute(text("DELETE FROM tasks WHERE goal_id = :g"), {"g": gid})
    with engine.begin() as conn:
        stale = conn.execute(
            text(
                "SELECT COUNT(*) FROM task_variants tv "
                "WHERE NOT EXISTS (SELECT 1 FROM tasks t WHERE t.id = tv.task_id)"
            )
        ).scalar()
    print(f"  已删除 {len(task_ids)} 个任务，库中孤立三档记录 {stale} 条")

    # 再次自动生成今日计划，修复前这里会 503
    status, body = call("POST", f"/api/goals/{gid}/auto-adjust", {}, token=token)
    ok1 = status in (200, 201)
    print(f"  自动调节 HTTP {status} -> {body[:120] if not ok1 else '成功'}")

    # 再连点一次，确认幂等
    status2, body2 = call("POST", f"/api/goals/{gid}/auto-adjust", {}, token=token)
    ok1 = ok1 and status2 in (200, 201)
    print(f"  再次自动调节 HTTP {status2}")

    print("\n== 回归 2：题库覆盖度探测耗时 ==")
    started = time.time()
    status, body = call("GET", f"/api/goals/{gid}/question-banks", token=token)
    cost = time.time() - started
    ok2 = status == 200 and cost < 15
    print(f"  HTTP {status}，耗时 {cost:.1f} 秒（阈值 15 秒）")

    # 二次请求应命中缓存，明显更快
    started = time.time()
    status_c, _ = call("GET", f"/api/goals/{gid}/question-banks", token=token)
    cost_c = time.time() - started
    print(f"  二次请求 HTTP {status_c}，耗时 {cost_c:.1f} 秒")

    print("\n结果：")
    print(f"  {'通过' if ok1 else '未通过'}  脏数据下自动调节不再 503")
    print(f"  {'通过' if ok2 else '未通过'}  题库探测耗时回到可接受范围")

    # 清理测试账号数据
    with Session(engine) as db:
        goal = db.get(Goal, gid)
        if goal:
            db.delete(goal)
            db.commit()
        user = db.get(User, user_id)
        if user:
            db.delete(user)
            db.commit()

    return 0 if (ok1 and ok2) else 2


if __name__ == "__main__":
    sys.exit(main())