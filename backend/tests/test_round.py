"""一天一轮：没计时停在上课，计时做满进入做题，测错进入订正。"""

from datetime import datetime, timedelta

from app.models import FocusSession, Goal, KnowledgePoint, Mastery, QuizAttempt, Task, User
from app.services.round import today_round


TODAY = datetime.utcnow().date()


def _user(db, username):
    user = User(username=username, password_hash="x", nickname=username)
    db.add(user)
    db.flush()
    return user


def _goal(db, user):
    goal = Goal(
        user_id=user.id,
        exam_name="CET-4",
        exam_date=TODAY + timedelta(days=40),
        daily_minutes=90,
    )
    db.add(goal)
    db.flush()
    return goal


def _point(db, goal, name, mastery):
    point = KnowledgePoint(goal_id=goal.id, name=name, weight=1.0)
    db.add(point)
    db.flush()
    db.add(Mastery(user_id=goal.user_id, kp_id=point.id, value=mastery))
    db.flush()
    return point


def _task(db, user, goal, point):
    task = Task(
        user_id=user.id,
        goal_id=goal.id,
        kp_id=point.id,
        day=TODAY,
        title=f"练习：{point.name}",
        type="practice",
        duration_min=30,
        status="pending",
        priority=3,
        source="plan",
    )
    db.add(task)
    db.flush()
    return task


def test_round_stays_on_class_until_the_timer_starts(db):
    user = _user(db, "round_attend")
    goal = _goal(db, user)
    point = _point(db, goal, "非谓语动词", 0.3)
    _task(db, user, goal, point)
    db.commit()

    card = today_round(db, user, goal, today=TODAY)

    assert card["phase"] == "attend"
    assert [step["done"] for step in card["steps"]] == [False, False, False, False]


def test_round_moves_to_quiz_after_the_timer_is_completed(db):
    user = _user(db, "round_try")
    goal = _goal(db, user)
    point = _point(db, goal, "非谓语动词", 0.3)
    task = _task(db, user, goal, point)
    now = datetime.utcnow()
    db.add(
        FocusSession(
            user_id=user.id,
            goal_id=goal.id,
            task_id=task.id,
            planned_minutes=30,
            actual_minutes=30,
            status="completed",
            started_at=now - timedelta(minutes=30),
            ended_at=now,
        )
    )
    db.commit()

    card = today_round(db, user, goal, today=TODAY)

    assert card["phase"] == "try"
    assert card["steps"][0]["done"] is True
    assert card["steps"][1]["done"] is True
    assert card["steps"][2]["done"] is False


def test_round_moves_to_correction_when_the_quiz_is_wrong(db):
    user = _user(db, "round_fix")
    goal = _goal(db, user)
    point = _point(db, goal, "非谓语动词", 0.3)
    task = _task(db, user, goal, point)
    now = datetime.utcnow()
    db.add(
        FocusSession(
            user_id=user.id,
            goal_id=goal.id,
            task_id=task.id,
            planned_minutes=30,
            actual_minutes=30,
            status="completed",
            started_at=now - timedelta(minutes=30),
            ended_at=now - timedelta(minutes=1),
        )
    )
    db.add(
        QuizAttempt(
            quiz_id="round-fix",
            user_id=user.id,
            goal_id=goal.id,
            score=40,
            correct=1,
            total=3,
            wrong_count=2,
            created_at=now,
        )
    )
    db.commit()

    card = today_round(db, user, goal, today=TODAY)

    assert card["phase"] == "fix"
    assert card["steps"][3]["done"] is False
    assert card["quiz_wrong"] == 2
