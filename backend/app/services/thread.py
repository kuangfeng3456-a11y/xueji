"""全站共用的「这一处」：今天要补的那一个知识点。

上课、做题、订正、进度都读同一份，不再各页各找一个弱项。
只返回任务名、掌握度和近 7 天错题数，不展开错题内容。
"""

from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import FocusSession, Goal, KnowledgePoint, Mastery, Mistake, Task, User


def _blank() -> dict:
    return {
        "state": "idle",
        "kp_id": None,
        "kp_name": "",
        "mastery": 0.0,
        "task_id": None,
        "task_title": "",
        "minutes": 0,
        "reason": "",
        "mistake_count": 0,
        "source": "",
    }


def _mistake_count(db: Session, user_id: int, goal_id: int, kp_id: int, today: date) -> int:
    since = datetime.combine(today - timedelta(days=6), datetime.min.time())
    count = db.scalar(
        select(func.count(Mistake.id)).where(
            Mistake.user_id == user_id,
            Mistake.goal_id == goal_id,
            Mistake.kp_id == kp_id,
            Mistake.created_at >= since,
        )
    )
    return int(count or 0)


def current_thread(db: Session, user: User, goal: Goal, today: Optional[date] = None) -> dict:
    today = today or date.today()
    card = _blank()
    session = db.scalar(
        select(FocusSession)
        .where(
            FocusSession.user_id == user.id,
            FocusSession.goal_id == goal.id,
            FocusSession.status == "active",
        )
        .order_by(FocusSession.started_at.desc())
        .limit(1)
    )
    pending = db.scalars(
        select(Task)
        .where(
            Task.user_id == user.id,
            Task.goal_id == goal.id,
            Task.day == today,
            Task.status == "pending",
        )
        .order_by(Task.priority.desc(), Task.id.asc())
    ).all()
    task = None
    if session is not None and session.task_id:
        task = db.get(Task, session.task_id)
    if task is None and pending:
        task = pending[0]

    point = None
    if task is not None and task.kp_id:
        point = db.get(KnowledgePoint, task.kp_id)
        if point is not None and point.goal_id != goal.id:
            point = None
    if point is None and task is None:
        rows = db.execute(
            select(KnowledgePoint, Mastery.value)
            .outerjoin(
                Mastery,
                (Mastery.kp_id == KnowledgePoint.id) & (Mastery.user_id == user.id),
            )
            .where(KnowledgePoint.goal_id == goal.id)
        ).all()
        if not rows:
            return card
        point = min(rows, key=lambda item: item[1] if item[1] is not None else 0.0)[0]

    mastery = 0.0
    if point is not None:
        record = db.scalar(
            select(Mastery).where(Mastery.user_id == user.id, Mastery.kp_id == point.id)
        )
        mastery = round(record.value, 3) if record else 0.0

    if session is not None:
        state = "focusing"
    elif task is not None and (task.type == "remedial" or task.source == "steer"):
        state = "fix"
    elif task is not None:
        state = "do"
    elif point is not None:
        state = "clear"
    else:
        return card

    card.update(
        {
            "state": state,
            "kp_id": point.id if point else None,
            "kp_name": point.name if point else "",
            "mastery": mastery,
            "task_id": task.id if task else None,
            "task_title": task.title if task else "",
            "minutes": task.duration_min if task else 0,
            "reason": (task.reason or "")[:160] if task else "",
            "mistake_count": _mistake_count(db, user.id, goal.id, point.id, today) if point else 0,
            "source": task.source if task else "weak",
        }
    )
    return card
