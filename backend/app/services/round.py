"""一天一轮：上课、计时、做题、订正。阶段只由真实记录推进。"""

from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import FocusSession, Goal, QuizAttempt, Task, User
from .thread import current_thread


def _step(key: str, label: str, done: bool, detail: str) -> dict:
    return {"key": key, "label": label, "done": done, "detail": detail}


def today_round(db: Session, user: User, goal: Goal, today: Optional[date] = None) -> dict:
    today = today or date.today()
    card = current_thread(db, user, goal, today)
    if card.get("state") == "idle" or not (card.get("kp_name") or card.get("task_title")):
        return {"phase": "idle", "steps": [], **card}

    start = datetime.combine(today, datetime.min.time())
    end = start + timedelta(days=1)
    task = db.get(Task, card["task_id"]) if card.get("task_id") else None
    sessions = []
    if task is not None:
        sessions = db.scalars(
            select(FocusSession)
            .where(
                FocusSession.user_id == user.id,
                FocusSession.goal_id == goal.id,
                FocusSession.task_id == task.id,
                FocusSession.started_at >= start,
                FocusSession.started_at < end,
            )
            .order_by(FocusSession.started_at.asc())
        ).all()
    active = next((item for item in sessions if item.status == "active"), None)
    finished = next((item for item in reversed(sessions) if item.status == "completed"), None)
    timed = bool(finished) or (task is not None and task.status == "done")
    sat_down = bool(sessions) or timed
    anchor = None
    if finished is not None and finished.ended_at:
        anchor = finished.ended_at
    elif task is not None and task.done_at:
        anchor = task.done_at
    elif finished is not None:
        anchor = finished.started_at
    if task is None:
        anchor = start

    attempt = None
    if anchor is not None:
        attempt = db.scalar(
            select(QuizAttempt)
            .where(
                QuizAttempt.user_id == user.id,
                QuizAttempt.goal_id == goal.id,
                QuizAttempt.created_at >= anchor,
                QuizAttempt.created_at < end,
            )
            .order_by(QuizAttempt.id.desc())
            .limit(1)
        )

    if task is None:
        attend_done, time_done = True, True
        attend_detail, time_detail = "今天没有要上的新课", "今天没有要打卡的计时"
    else:
        attend_done = sat_down
        time_done = timed
        attend_detail = "这节已经开始" if attend_done else "先看这一处，再去计时"
        if active is not None:
            time_detail = "计时进行中"
        elif time_done:
            minutes = finished.actual_minutes if finished is not None else task.duration_min
            time_detail = f"已记下 {minutes} 分钟"
        else:
            time_detail = "计时做满才会进入做题"

    if attempt is None:
        try_done = False
        try_detail = "还没测这 3 题"
        fix_done = False
        fix_detail = "做完题才知道要不要改"
        phase = "attend" if task is not None and not attend_done else "time" if task is not None and not time_done else "try"
    elif attempt.wrong_count:
        try_done = True
        try_detail = f"测过，{attempt.score} 分"
        fix_done = False
        fix_detail = f"这轮有 {attempt.wrong_count} 道要改"
        phase = "fix"
    else:
        try_done = True
        try_detail = f"测过，{attempt.score} 分"
        fix_done = True
        fix_detail = "这轮没有要改的"
        phase = "done"

    if active is not None:
        phase = "time"

    steps = [
        _step("attend", "上课", attend_done, attend_detail),
        _step("time", "计时", time_done, time_detail),
        _step("try", "做题", try_done, try_detail),
        _step("fix", "订正", fix_done, fix_detail),
    ]
    card.update(
        {
            "phase": phase,
            "steps": steps,
            "focusing": active is not None,
            "quiz_score": attempt.score if attempt else None,
            "quiz_wrong": attempt.wrong_count if attempt else 0,
        }
    )
    return card
