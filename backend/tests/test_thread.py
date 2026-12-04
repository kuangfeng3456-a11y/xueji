"""全站「这一处」：补练优先于普通任务，没有任务时落到最弱的知识点。"""

from datetime import date, timedelta

from app.models import Goal, KnowledgePoint, Mastery, Task, User
from app.services.thread import current_thread


TODAY = date.today()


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


def test_thread_prefers_the_highest_priority_pending_task(db):
    user = _user(db, "thread_me")
    goal = _goal(db, user)
    weak = _point(db, goal, "非谓语动词", 0.2)
    other = _point(db, goal, "阅读", 0.8)
    db.add(
        Task(
            user_id=user.id,
            goal_id=goal.id,
            kp_id=other.id,
            day=TODAY,
            title="学习：阅读",
            type="study",
            duration_min=30,
            status="pending",
            priority=1,
            source="plan",
        )
    )
    remedial = Task(
        user_id=user.id,
        goal_id=goal.id,
        kp_id=weak.id,
        day=TODAY,
        title="针对弱项：非谓语动词",
        type="remedial",
        duration_min=20,
        status="pending",
        priority=9,
        source="steer",
        reason="随堂测答错了",
    )
    db.add(remedial)
    db.commit()

    card = current_thread(db, user, goal, today=TODAY)

    assert card["state"] == "fix"
    assert card["kp_name"] == "非谓语动词"
    assert card["task_id"] == remedial.id
    assert card["minutes"] == 20
    assert card["mastery"] == 0.2


def test_thread_without_a_task_uses_the_weakest_point(db):
    user = _user(db, "thread_weak")
    goal = _goal(db, user)
    _point(db, goal, "写作", 0.9)
    _point(db, goal, "听力", 0.15)
    db.commit()

    card = current_thread(db, user, goal, today=TODAY)

    assert card["state"] == "clear"
    assert card["kp_name"] == "听力"
    assert card["task_id"] is None
    assert card["mastery"] == 0.15
