"""冷启动数据量：诊断页在练习记录不足时标明「还不能下结论」。"""

from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Mistake, QuizAttempt, Task

REQUIRED_PRACTICE = 3


def practice_samples(db: Session, user_id: int, goal_id: int) -> int:
    """错题、随堂测、已完成任务各算一次练习。三条计数合成一次往返。"""
    mistake_count = (
        select(func.count(Mistake.id))
        .where(Mistake.user_id == user_id, Mistake.goal_id == goal_id)
        .scalar_subquery()
    )
    quiz_count = (
        select(func.count(QuizAttempt.id))
        .where(QuizAttempt.user_id == user_id, QuizAttempt.goal_id == goal_id)
        .scalar_subquery()
    )
    done_count = (
        select(func.count(Task.id))
        .where(Task.user_id == user_id, Task.goal_id == goal_id, Task.status == "done")
        .scalar_subquery()
    )
    mistakes, quizzes, done = db.execute(select(mistake_count, quiz_count, done_count)).one()
    return int(mistakes or 0) + int(quizzes or 0) + int(done or 0)


def practice_status(
    db: Session, user_id: int, goal_id: int, required: int = REQUIRED_PRACTICE, samples: Optional[int] = None
) -> dict:
    if samples is None:
        samples = practice_samples(db, user_id, goal_id)
    short = max(required - samples, 0)
    if short:
        message = f"数据积累中：再完成 {short} 次练习后开启诊断（当前 {samples}/{required}）"
    else:
        message = f"已有 {samples} 次练习记录，诊断可以参考"
    return {
        "insufficient_data": samples < required,
        "samples": samples,
        "required": required,
        "message": message,
    }


def attach_status(db: Session, user_id: int, goal_id: int, payload: dict, samples: Optional[int] = None) -> dict:
    payload["data_status"] = practice_status(db, user_id, goal_id, samples=samples)
    return payload
