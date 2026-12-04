"""今日练习里的「讲出来」：规则判断、模型越界回退、与原闭环互不干扰。"""

import asyncio

from datetime import date

from app.models import KnowledgePoint, PracticeTeachback, Task, FocusSession
from app.services import practice as practice_service
from app.services.practice_loop import loop_status
from app.services.practice_teach import rule_judge, submit_teachback, teachback_progress
from datetime import datetime


class _FakeLLM:
    def __init__(self, chat):
        self.available = True
        self.chat_json = chat


def _point(db, goal, name, parent_id=None):
    point = KnowledgePoint(goal_id=goal.id, name=name, parent_id=parent_id)
    db.add(point)
    db.commit()
    db.refresh(point)
    return point


def _today_session(db, user, goal, names=("OSPF", "RIP")):
    parent = _point(db, goal, "路由协议")
    points = [_point(db, goal, name, parent_id=parent.id) for name in names]
    lesson = Task(
        user_id=user.id,
        goal_id=goal.id,
        kp_id=points[0].id,
        day=date.today(),
        title=f"看 {points[0].name} 导论",
        type="study",
        duration_min=20,
        status="done",
    )
    db.add(lesson)
    db.commit()
    db.refresh(lesson)
    now = datetime.utcnow()
    db.add(
        FocusSession(
            user_id=user.id,
            goal_id=goal.id,
            task_id=lesson.id,
            planned_minutes=20,
            actual_minutes=20,
            status="completed",
            started_at=now,
            ended_at=now,
        )
    )
    db.commit()
    started = practice_service.start_session(
        db, user, goal, round_size=5, mode="recall", filter_key="today", item_types=["kp"]
    )
    return started, points


def test_today_answer_opens_teachback_due_does_not(db, db_user_goal):
    user, goal = db_user_goal
    started, points = _today_session(db, user, goal)
    first = started["items"][0]
    answered = practice_service.answer_session_item(
        db, user, goal, started["session_id"], first["item_key"], remembered=True
    )
    teach = answered["teachback"]
    assert teach and teach["needed"] is True
    assert teach["title"]
    assert "自己的话" in teach["prompt"] or "讲一句" in teach["prompt"]
    # 易混点必须来自真实并列知识点，不能是编造的名字
    assert "RIP" in teach["prompt"] or "OSPF" in teach["prompt"]
    assert answered["newly_counted"] is True
    assert answered["daily"]["completed"] == 1

    other = practice_service.start_session(
        db, user, goal, round_size=5, mode="recall", filter_key="due", item_types=["kp"]
    )
    due_item = other["items"][0]
    due_answered = practice_service.answer_session_item(
        db, user, goal, other["session_id"], due_item["item_key"], remembered=True
    )
    assert due_answered.get("teachback") in (None, {})


def test_rule_judge_pass_probe_and_contrast():
    facts = {"title": "OSPF", "answer": "链路状态协议", "parent": "路由协议", "sibling": "RIP"}
    passed = rule_judge("OSPF 是链路状态协议，和 RIP 的距离矢量不同，不能互换。", facts)
    assert passed["verdict"] == "pass"
    assert passed["engine"] == "rule"

    short = rule_judge("OSPF", facts)
    assert short["verdict"] == "probe"
    assert "RIP" in short["followup"]

    confused = rule_judge("OSPF 就是 RIP，两者一样。", facts, round_no=2)
    assert confused["verdict"] == "contrast"
    assert "RIP" in confused["reason"]
    assert "BGP" not in confused["reason"]


def test_submit_probe_then_pass_does_not_change_daily(db, db_user_goal):
    user, goal = db_user_goal
    started, _points = _today_session(db, user, goal)
    first = started["items"][0]
    answered = practice_service.answer_session_item(
        db, user, goal, started["session_id"], first["item_key"], remembered=True
    )
    before = answered["daily"]["completed"]
    first_round = asyncio.run(
        submit_teachback(
            db, user, goal, started["session_id"], first["item_key"], "就是它"
        )
    )
    assert first_round["verdict"] == "probe"
    assert first_round["done"] is False
    assert first_round["teachback"]["round"] == 2
    assert first_round["daily"]["teachback_pending"] >= 1

    second = asyncio.run(
        submit_teachback(
            db,
            user,
            goal,
            started["session_id"],
            first["item_key"],
            "OSPF 用链路状态，和 RIP 不同，不能当成 RIP 来用。",
        )
    )
    assert second["verdict"] == "pass"
    assert second["done"] is True
    assert second["daily"]["teachback_passed"] >= 1
    # 讲解不另计今日独立完成
    progress = practice_service.daily_progress(db, user.id, goal.id)
    assert progress["completed"] == before


def test_llm_invalid_or_invented_terms_fall_back_to_rule(db, db_user_goal, monkeypatch):
    user, goal = db_user_goal
    started, _points = _today_session(db, user, goal)
    first = started["items"][0]
    practice_service.answer_session_item(
        db, user, goal, started["session_id"], first["item_key"], remembered=True
    )

    from app.services import practice_teach as teach_mod

    async def fake_chat_json(*args, **kwargs):
        return {
            "verdict": "pass",
            "reason": "你提到了BGP和IS-IS，还编了一段视频讲解。",
            "followup": "",
        }

    monkeypatch.setattr(teach_mod, "llm", _FakeLLM(fake_chat_json))
    result = asyncio.run(
        submit_teachback(
            db,
            user,
            goal,
            started["session_id"],
            first["item_key"],
            "OSPF 是链路状态，和 RIP 的计算方式不同。",
        )
    )
    assert result["engine"] == "rule"
    assert result["verdict"] == "pass"
    assert "BGP" not in result["reason"]
    assert "视频" not in result["reason"]


def test_llm_timeout_falls_back_to_rule(db, db_user_goal, monkeypatch):
    user, goal = db_user_goal
    started, _points = _today_session(db, user, goal)
    first = started["items"][0]
    practice_service.answer_session_item(
        db, user, goal, started["session_id"], first["item_key"], remembered=True
    )
    from app.services import practice_teach as teach_mod

    async def hang(*args, **kwargs):
        await asyncio.sleep(2)
        return {"verdict": "pass", "reason": "不该等到这里", "followup": ""}

    monkeypatch.setattr(teach_mod, "LLM_TIMEOUT", 0.2)
    monkeypatch.setattr(teach_mod, "llm", _FakeLLM(hang))
    result = asyncio.run(
        submit_teachback(
            db,
            user,
            goal,
            started["session_id"],
            first["item_key"],
            "OSPF 是链路状态协议，和 RIP 不同。",
        )
    )
    assert result["engine"] == "rule"
    assert result["verdict"] in {"pass", "probe", "contrast"}
    assert "不该等到这里" not in result["reason"]


def test_valid_llm_judgment_is_used(db, db_user_goal, monkeypatch):
    user, goal = db_user_goal
    started, _points = _today_session(db, user, goal)
    first = started["items"][0]
    practice_service.answer_session_item(
        db, user, goal, started["session_id"], first["item_key"], remembered=True
    )
    from app.services import practice_teach as teach_mod

    async def ok_chat(*args, **kwargs):
        return {"verdict": "probe", "reason": "还没把 OSPF 和 RIP 分开。", "followup": "OSPF 和 RIP 差在哪？"}

    monkeypatch.setattr(teach_mod, "llm", _FakeLLM(ok_chat))
    result = asyncio.run(
        submit_teachback(
            db, user, goal, started["session_id"], first["item_key"], "我大概知道 OSPF。"
        )
    )
    assert result["engine"] == "llm"
    assert result["verdict"] == "probe"
    assert "RIP" in result["followup"]


def test_apply_item_does_not_open_teachback(db, db_user_goal):
    user, goal = db_user_goal
    started, points = _today_session(db, user, goal)
    first = next(item for item in started["items"] if item["kp_id"] == points[0].id)
    answered = practice_service.answer_session_item(
        db, user, goal, started["session_id"], first["item_key"], remembered=True
    )
    nxt = answered["queue_next"]
    assert nxt and nxt["kind"] == "apply"
    follow = practice_service.answer_session_item(
        db, user, goal, started["session_id"], nxt["item_key"], chosen_key=nxt["correct_key"]
    )
    assert follow.get("teachback") in (None, {})


def test_status_and_loop_surface_teachback(db, db_user_goal):
    user, goal = db_user_goal
    started, _points = _today_session(db, user, goal)
    first = started["items"][0]
    practice_service.answer_session_item(
        db, user, goal, started["session_id"], first["item_key"], remembered=True
    )
    status = practice_service.status(db, user, goal)
    assert status["daily"]["teachback_pending"] >= 1
    assert status["daily"]["teachback_line"]
    loop = loop_status(db, user, goal, date.today(), ensure_assignments=False)
    assert loop["practice_today"]["teachback_pending"] >= 1
    assert "讲" in (loop["practice_today"]["teachback_line"] or "")
