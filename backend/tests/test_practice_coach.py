"""今日轨迹、当场诊断和学以致用，以及它们与原有练习闭环的衔接。"""

from datetime import date, datetime, timedelta

from app.models import FocusSession, KnowledgePoint, Mistake, Task
from app.services import practice as practice_service
from app.services.practice_coach import diagnose_attempt, today_trail
from app.services.practice_loop import loop_status


def _point(db, goal, name, parent_id=None, weight=1.0):
    point = KnowledgePoint(goal_id=goal.id, name=name, parent_id=parent_id, weight=weight)
    db.add(point)
    db.commit()
    db.refresh(point)
    return point


def _task(db, user, goal, title, kp, type_="study", status="done"):
    row = Task(
        user_id=user.id,
        goal_id=goal.id,
        kp_id=kp.id if kp else None,
        day=date.today(),
        title=title,
        type=type_,
        duration_min=20,
        status=status,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _focus(db, user, goal, task, minutes=25):
    now = datetime.utcnow()
    row = FocusSession(
        user_id=user.id,
        goal_id=goal.id,
        task_id=task.id,
        planned_minutes=minutes,
        actual_minutes=minutes,
        status="completed",
        started_at=now,
        ended_at=now,
    )
    db.add(row)
    db.commit()
    return row


def _mistake(db, user, goal, kp, question, user_answer, correct_answer):
    row = Mistake(
        user_id=user.id,
        goal_id=goal.id,
        kp_id=kp.id,
        question=question,
        user_answer=user_answer,
        correct_answer=correct_answer,
        category="concept",
        category_label="概念不清",
    )
    db.add(row)
    db.commit()
    return row


def test_today_trail_follows_real_lesson_focus_and_quiz(db, db_user_goal):
    user, goal = db_user_goal
    parent = _point(db, goal, "路由协议")
    ospf = _point(db, goal, "OSPF", parent_id=parent.id)
    rip = _point(db, goal, "RIP", parent_id=parent.id)
    lesson = _task(db, user, goal, "看 OSPF 导论", ospf, type_="study")
    _focus(db, user, goal, lesson, minutes=30)
    _mistake(db, user, goal, rip, "RIP 的度量是什么", "带宽", "跳数")

    trail = today_trail(db, user, goal)
    assert trail["empty"] is False
    assert trail["lesson_count"] == 1
    assert trail["focus_minutes"] == 30
    assert trail["quiz_wrong"] == 1
    assert trail["kp_ids"][0] == rip.id
    assert ospf.id in trail["kp_ids"]
    assert "RIP" in trail["reason"]
    assert "30" in trail["reason"]

    started = practice_service.start_session(
        db, user, goal, round_size=5, mode="recall", filter_key="today", item_types=["kp"]
    )
    keys = [item["item_key"] for item in started["items"]]
    assert f"kp:{rip.id}" in keys
    assert f"kp:{ospf.id}" in keys
    assert keys[0] == f"kp:{rip.id}"
    assert started["filter"] == "today"
    assert started["trail"]["fallback"] is False
    assert "RIP" in (started["coach_line"] or started["trail"]["reason"])


def test_empty_today_trail_falls_back_to_due(db, db_user_goal):
    user, goal = db_user_goal
    point = _point(db, goal, "VLAN")
    started = practice_service.start_session(
        db, user, goal, round_size=5, mode="recall", filter_key="today", item_types=["kp"]
    )
    assert started["items"]
    assert started["items"][0]["item_key"] == f"kp:{point.id}"
    assert started["trail"]["empty"] is True
    assert started["trail"]["fallback"] is True
    assert "还没有" in started["coach_line"] or "还没有" in started["trail"]["reason"]


def test_diagnosis_uses_real_contrast(db, db_user_goal):
    item = {
        "title": "OSPF",
        "prompt": "OSPF 用什么算法计算最短路径？",
        "answer": "Dijkstra",
        "options": [
            {"key": "A", "text": "Bellman-Ford"},
            {"key": "B", "text": "Dijkstra"},
        ],
        "correct_key": "B",
    }
    diagnosis = diagnose_attempt(
        item, correct=False, chosen_key="A", mode="choice_meaning"
    )
    assert diagnosis["ok"] is False
    assert "Bellman-Ford" in diagnosis["contrast"]
    assert "Dijkstra" in diagnosis["contrast"]
    assert "抽卡" not in diagnosis["contrast"]


def test_today_correct_inserts_apply_without_double_count(db, db_user_goal):
    user, goal = db_user_goal
    parent = _point(db, goal, "路由协议")
    ospf = _point(db, goal, "OSPF", parent_id=parent.id)
    rip = _point(db, goal, "RIP", parent_id=parent.id)
    lesson = _task(db, user, goal, "看 OSPF 导论", ospf)
    _focus(db, user, goal, lesson, minutes=20)

    started = practice_service.start_session(
        db, user, goal, round_size=5, mode="recall", filter_key="today", item_types=["kp"]
    )
    first = next(item for item in started["items"] if item["kp_id"] == ospf.id)
    answered = practice_service.answer_session_item(
        db, user, goal, started["session_id"], first["item_key"], remembered=True
    )
    assert answered["correct"] is True
    assert answered["newly_counted"] is True
    assert answered["daily"]["completed"] == 1
    assert answered["streak"] >= 1
    assert answered["coach_line"]
    nxt = answered["queue_next"]
    assert nxt is not None
    assert nxt["kind"] == "apply"
    assert nxt["mode"] == "choice_meaning"
    assert nxt["ref"] == str(ospf.id)
    assert nxt["item_key"].endswith(":apply")
    assert any(item["item_key"] == nxt["item_key"] for item in answered["items"])

    follow = practice_service.answer_session_item(
        db, user, goal, started["session_id"], nxt["item_key"], chosen_key=nxt["correct_key"]
    )
    assert follow["correct"] is True
    assert follow["newly_counted"] is False
    assert follow["daily"]["completed"] == 1
    # 回忆轮里插入的应用题按自身方式判分
    assert follow["recap"]["mode"] == "choice_meaning"


def test_wrong_answer_steers_or_injects_same_point(db, db_user_goal):
    user, goal = db_user_goal
    parent = _point(db, goal, "交换")
    vlan = _point(db, goal, "VLAN", parent_id=parent.id)
    stp = _point(db, goal, "STP", parent_id=parent.id)
    lesson = _task(db, user, goal, "看 VLAN", vlan)
    _focus(db, user, goal, lesson, minutes=15)
    _mistake(db, user, goal, vlan, "VLAN 用来做什么", "加密", "划分广播域")

    started = practice_service.start_session(
        db, user, goal, round_size=5, mode="recall", filter_key="today", item_types=["kp"]
    )
    current = started["items"][0]
    assert current["kp_id"] == vlan.id
    answered = practice_service.answer_session_item(
        db, user, goal, started["session_id"], current["item_key"], remembered=False
    )
    assert answered["correct"] is False
    assert answered["newly_counted"] is False
    assert "VLAN" in (answered["diagnosis"]["contrast"] + answered["coach_line"])
    nxt = answered["queue_next"]
    assert nxt is not None
    assert nxt["kp_id"] == vlan.id
    assert nxt["item_key"] != current["item_key"]


def test_due_filter_does_not_inject_apply(db, db_user_goal):
    user, goal = db_user_goal
    _point(db, goal, "OSPF")
    _point(db, goal, "RIP")
    started = practice_service.start_session(
        db, user, goal, round_size=5, mode="recall", filter_key="due", item_types=["kp"]
    )
    first = started["items"][0]
    original_len = len(started["items"])
    answered = practice_service.answer_session_item(
        db, user, goal, started["session_id"], first["item_key"], remembered=True
    )
    assert answered.get("queue_next") is None
    assert len(answered["items"]) == original_len


def test_status_and_loop_include_trail_fields(db, db_user_goal):
    user, goal = db_user_goal
    point = _point(db, goal, "OSPF")
    lesson = _task(db, user, goal, "看 OSPF 导论", point)
    _focus(db, user, goal, lesson, minutes=12)
    payload = practice_service.status(db, user, goal)
    assert "today" in payload["filters"]
    assert payload["daily"]["focus_minutes"] == 12
    assert payload["daily"]["lesson_count"] == 1
    assert payload["coach_line"]
    assert payload["trail"]["empty"] is False

    loop = loop_status(db, user, goal, date.today(), ensure_assignments=False)
    assert loop["practice_today"]["focus_minutes"] == 12
    assert loop["practice_today"]["trail_reason"]
    assert loop["practice_today"]["coach_line"]
