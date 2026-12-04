import json
import threading
from datetime import date, datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..agents.coach import _rule_message
from ..agents.skills import list_skills
from ..cache import cache
from ..config import settings
from ..database import SessionLocal, get_db
from ..deps import get_current_user, get_user_goal
from ..models import DailyReview, Goal, KnowledgePoint, Mastery, Mistake, ReplanLog, Task, User
from ..schemas import (
    AssignmentBrief,
    AutoAdjustOut,
    DailyReviewIn,
    DailyReviewOut,
    DashboardOut,
    GoalOut,
    LoopStepOut,
    MasteryOut,
    MistakeOut,
    PracticeTodayOut,
    ReplanChange,
    RhythmOut,
    TodayDigestOut,
    UserOut,
    WeekMarkOut,
)
from ..services.planner import task_to_dict
from ..services.practice import daily_progress
from ..services.practice_coach import today_trail
from ..services.practice_loop import ensure_assignment_tasks, loop_status
from ..services.thread import current_thread
from ..services.round import today_round
from ..services.rhythm import build_rhythm
from ..services.rules import calc_streak, days_left

router = APIRouter(tags=["首页与元信息"])


def _practice_today_out(payload: Optional[dict]) -> Optional[PracticeTodayOut]:
    if not payload:
        return None
    data = dict(payload)
    if isinstance(data.get("day"), str):
        data["day"] = date.fromisoformat(data["day"])
    return PracticeTodayOut(**data)


def _loop_fields(status: dict) -> dict:
    return {
        "loop_steps": [LoopStepOut(**item) for item in status.get("loop_steps") or []],
        "week_activity": [WeekMarkOut(**item) for item in status.get("week_activity") or []],
        "next_step": status.get("next_step") or "",
        "today_digest": TodayDigestOut(**status["today_digest"]) if status.get("today_digest") else None,
        "assignments": [AssignmentBrief(**item) for item in status.get("assignments") or []],
        "practice_today": _practice_today_out(status.get("practice_today")),
    }

def _review_suggestion(
    energy: int,
    next_pace: str,
    done: int,
    total: int,
) -> str:
    bits = []
    if energy <= 2:
        bits.append("今天精力偏低，明天把高难度任务往后挪，先做短复习和错题。")
    elif energy >= 5:
        bits.append("精力很好，明天可以保留高收益密度的学习任务。")
    if next_pace == "lighter":
        bits.append("已记下你希望放缓：明天建议把计划时长下调一成，优先复习薄弱点。")
    elif next_pace == "heavier":
        bits.append("已记下你希望加码：明天可在预算内增加一轮练习，但不要连续两天超负荷。")
    if total and done == total:
        bits.append("今日任务已全部完成，这份复盘会作为明天排期的参考。")
    elif total and done == 0:
        bits.append("今天还没完成任务，可以先从最短的一条开始计时。")
    return " ".join(bits) or "已记录今日复盘，明天会按你的节奏继续排任务。"


def _practice_review_note(completed: int, target: int, trail_reason: str = "") -> str:
    if target <= 0:
        return trail_reason or ""
    if completed >= target:
        note = f"今天独立完成已经到 {completed}/{target}。"
    elif completed:
        note = f"今天独立完成 {completed}/{target}，还差 {target - completed} 项。"
    else:
        note = f"今天还没有计入独立完成，目标是 {target} 项。先回想再核对的才计入，只对照提示的不算。"
    if trail_reason:
        return f"{trail_reason} {note}".strip()
    return note


def _task_stats_for_day(db: Session, user_id: int, goal_id: int, day_value: date) -> tuple:
    rows = db.scalars(
        select(Task).where(
            Task.user_id == user_id,
            Task.goal_id == goal_id,
            Task.day == day_value,
            Task.status != "skipped",
        )
    ).all()
    done = [row for row in rows if row.status == "done"]
    return (
        len(done),
        len(rows),
        sum(row.duration_min for row in rows),
        sum(row.duration_min for row in done),
    )


def _daily_review_out(db: Session, row: DailyReview) -> DailyReviewOut:
    done, total, planned, done_minutes = _task_stats_for_day(db, row.user_id, row.goal_id, row.day)
    progress = daily_progress(db, row.user_id, row.goal_id, row.day)
    suggestion = _review_suggestion(row.energy, row.next_pace or "same", done, total)
    trail_reason = ""
    owner = db.get(User, row.user_id)
    goal = db.get(Goal, row.goal_id)
    if owner is not None and goal is not None:
        trail_reason = (today_trail(db, owner, goal, row.day).get("reason") or "")
    from ..services.practice_teach import teachback_progress

    taught = teachback_progress(db, row.user_id, row.goal_id, row.day)
    teach_line = taught.get("teachback_line") or ""
    if taught.get("teachback_passed") or taught.get("teachback_pending"):
        teach_line = (
            f"今天已讲清 {taught.get('teachback_passed') or 0} 个点"
            + (f"，还有 {taught.get('teachback_pending')} 个待讲。" if taught.get("teachback_pending") else "。")
        )
    practice_note = _practice_review_note(progress["completed"], progress["target"], trail_reason)
    if teach_line:
        practice_note = f"{practice_note} {teach_line}".strip()
    if practice_note:
        suggestion = (suggestion + " " + practice_note).strip()
    return DailyReviewOut(
        id=row.id,
        day=row.day,
        energy=row.energy,
        hard_note=row.hard_note or "",
        extra_learned=row.extra_learned or "",
        next_pace=row.next_pace or "same",
        suggestion=suggestion,
        completed_tasks=done,
        planned_minutes=planned,
        done_minutes=done_minutes,
        practice_completed=progress["completed"],
        practice_target=progress["target"],
        updated_at=row.updated_at or row.created_at,
    )


def _today_review(db: Session, user_id: int, goal_id: int, day_value: date):
    row = db.scalar(
        select(DailyReview).where(
            DailyReview.user_id == user_id,
            DailyReview.goal_id == goal_id,
            DailyReview.day == day_value,
        )
    )
    return _daily_review_out(db, row) if row else None



def _recent_changes(db: Session, user_id: int, goal_id: int) -> List[ReplanChange]:
    log = db.scalar(
        select(ReplanLog)
        .where(ReplanLog.user_id == user_id, ReplanLog.goal_id == goal_id)
        .order_by(ReplanLog.created_at.desc())
    )
    if not log:
        return []
    try:
        items = json.loads(log.changes)
    except Exception:
        return []
    return [ReplanChange(**item) for item in items][:5]


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(
    goal_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DashboardOut:
    today = date.today()
    goal: Optional[Goal] = None
    if goal_id is not None:
        goal = get_user_goal(goal_id, user, db)
    else:
        goal = db.scalar(
            select(Goal).where(Goal.user_id == user.id).order_by(Goal.created_at.desc()).limit(1)
        )

    if goal is None:
        return DashboardOut(
            user=UserOut.model_validate(user),
            goal=None,
            today_tasks=[],
            today_minutes=0,
            streak=0,
            mastery=[],
            weak_points=[],
            mistake_count_7d=0,
            recent_mistakes=[],
            coach_message="欢迎来到学迹。先创建一个考试目标，再导入资料，我会为你排出每天该学什么。",
            latest_changes=[],
            auto_adjust=None,
            daily_review=None,
            **_loop_fields(loop_status(db, user, None, today)),
            server_date=today,
        )

    # 华为云 DCS SWR：软 90s / 硬 600s；写路径 invalidate_dashboard 递增版本即时失效
    dash_cache_key = (
        f"dashboard:v5:{user.id}:{goal.id}:{today.isoformat()}:{cache.dashboard_version(user.id)}"
    )
    cached_dash, fresh = cache.get_swr(dash_cache_key)
    if cached_dash is not None:
        try:
            out = DashboardOut(**cached_dash)
            if not fresh:
                _schedule_dashboard_refresh(user.id, goal.id, today, dash_cache_key)
            return out
        except Exception:
            pass

    payload = _build_dashboard_payload(db, user, goal, today)
    try:
        cache.set_swr(
            dash_cache_key,
            payload.model_dump(mode="json"),
            soft_ttl=90,
            hard_ttl=600,
        )
    except Exception:
        pass
    return payload


def _build_dashboard_payload(db: Session, user: User, goal: Goal, today: date) -> DashboardOut:
    """同步组装总览（规则教练文案，不调 LLM），供请求线程与后台回源共用。"""
    ensure_assignment_tasks(db, user, goal, today)
    remain_preview = days_left(goal.exam_date, today)
    auto_adjust = AutoAdjustOut(
        days_left=remain_preview,
        force_mode=bool(goal.force_mode),
        sprint_mode=remain_preview <= 7,
    )

    points = db.scalars(select(KnowledgePoint).where(KnowledgePoint.goal_id == goal.id)).all()
    point_map = {point.id: point for point in points}
    mastery_rows = (
        db.scalars(
            select(Mastery).where(
                Mastery.user_id == user.id,
                Mastery.kp_id.in_(list(point_map.keys())),
            )
        ).all()
        if point_map
        else []
    )
    mastery_map = {row.kp_id: row for row in mastery_rows}
    mastery_items = [
        MasteryOut(
            kp_id=point.id,
            kp_name=point.name,
            value=mastery_map.get(point.id).value if point.id in mastery_map else 0.0,
            next_review_at=mastery_map.get(point.id).next_review_at if point.id in mastery_map else None,
        )
        for point in points
    ]
    weak_points = sorted(mastery_items, key=lambda item: item.value)[:5]

    tasks = db.scalars(
        select(Task).where(
            Task.user_id == user.id,
            Task.goal_id == goal.id,
            Task.day == today,
            Task.status != "skipped",
        ).order_by(Task.priority.desc())
    ).all()
    today_tasks = [task_to_dict(task, point_map) for task in tasks]
    today_minutes = sum(task.duration_min for task in tasks)

    done_days = set(
        db.scalars(
            select(Task.day).where(
                Task.user_id == user.id,
                Task.goal_id == goal.id,
                Task.status == "done",
            )
        ).all()
    )
    streak = calc_streak(done_days, today)

    since = datetime.combine(today - timedelta(days=7), datetime.min.time())
    recent_mistakes_rows = db.scalars(
        select(Mistake)
        .where(Mistake.user_id == user.id, Mistake.goal_id == goal.id)
        .order_by(Mistake.created_at.desc())
        .limit(5)
    ).all()
    mistake_count = (
        db.scalar(
            select(func.count(Mistake.id)).where(
                Mistake.user_id == user.id,
                Mistake.goal_id == goal.id,
                Mistake.created_at >= since,
            )
        )
        or 0
    )
    recent_mistakes = [
        MistakeOut(
            id=row.id,
            question=row.question,
            user_answer=row.user_answer,
            correct_answer=row.correct_answer,
            category=row.category,
            category_label=row.category_label,
            suggestion=row.suggestion,
            source=row.source,
            image_url=row.image_url,
            created_at=row.created_at,
            kp_id=row.kp_id,
            kp_name=point_map.get(row.kp_id).name if row.kp_id and row.kp_id in point_map else None,
        )
        for row in recent_mistakes_rows
    ]

    remain = days_left(goal.exam_date, today)
    done_today = sum(1 for task in tasks if task.status == "done")
    cache_key = f"coach:{user.id}:{goal.id}:{today.isoformat()}:{len(tasks)}:{done_today}"
    cached = cache.get_json(cache_key)
    if cached:
        coach_text = cached.get("text", "")
    else:
        # 首屏不走大模型；与 use_llm=False 的 coach_message 等价
        coach_text = _rule_message(user, goal, tasks, streak, int(mistake_count), remain)
        cache.set_json(cache_key, {"text": coach_text}, ttl=600)

    task_agg = db.execute(
        select(
            func.count(Task.id),
            func.coalesce(func.sum(case((Task.status == "done", 1), else_=0)), 0),
        ).where(Task.user_id == user.id, Task.goal_id == goal.id)
    ).one()
    total_tasks = int(task_agg[0] or 0)
    done_tasks = int(task_agg[1] or 0)
    avg_mastery = (
        round(sum(row.value for row in mastery_rows) / len(mastery_rows), 3)
        if mastery_rows
        else 0.0
    )
    goal_out = GoalOut(
        id=goal.id,
        exam_name=goal.exam_name,
        exam_date=goal.exam_date,
        daily_minutes=goal.daily_minutes,
        force_mode=bool(goal.force_mode),
        min_daily_minutes=goal.min_daily_minutes,
        camera_required=bool(goal.camera_required),
        created_at=goal.created_at,
        days_left=remain,
        knowledge_count=len(points),
        avg_mastery=avg_mastery,
        completed_rate=round(done_tasks / total_tasks, 3) if total_tasks else 0.0,
    )

    return DashboardOut(
        user=UserOut.model_validate(user),
        goal=goal_out,
        today_tasks=today_tasks,
        today_minutes=today_minutes,
        streak=streak,
        mastery=mastery_items,
        weak_points=weak_points,
        mistake_count_7d=int(mistake_count),
        recent_mistakes=recent_mistakes,
        coach_message=coach_text,
        latest_changes=_recent_changes(db, user.id, goal.id),
        rhythm=RhythmOut(**build_rhythm(db, user.id, goal.id, today=today)),
        auto_adjust=auto_adjust,
        daily_review=_today_review(db, user.id, goal.id, today),
        **_loop_fields(loop_status(db, user, goal, today, ensure_assignments=False)),
        server_date=today,
    )


def _schedule_dashboard_refresh(
    user_id: int, goal_id: int, today: date, dash_cache_key: str
) -> None:
    """软过期后单飞回源，写回华为云 DCS，不挡当前请求。"""
    if not cache.try_lock(f"refresh:{dash_cache_key}", ttl=25):
        return

    def _run() -> None:
        db = SessionLocal()
        try:
            user = db.get(User, user_id)
            goal = db.get(Goal, goal_id)
            if not user or not goal:
                return
            payload = _build_dashboard_payload(db, user, goal, today)
            cache.set_swr(
                dash_cache_key,
                payload.model_dump(mode="json"),
                soft_ttl=90,
                hard_ttl=600,
            )
        except Exception:
            pass
        finally:
            db.close()

    threading.Thread(target=_run, daemon=True).start()


@router.get("/goals/{goal_id}/rhythm", response_model=RhythmOut)
def goal_rhythm(
    goal_id: int,
    days: int = Query(default=28, ge=7, le=60),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> RhythmOut:
    """双维度画像的第二维：常学时段、拖延规律与近期完成率。"""
    goal = get_user_goal(goal_id, user, db)
    return RhythmOut(**build_rhythm(db, user.id, goal.id, days=days))



@router.get("/goals/{goal_id}/daily-review", response_model=Optional[DailyReviewOut])
def get_daily_review(
    goal_id: int,
    day: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Optional[DailyReviewOut]:
    goal = get_user_goal(goal_id, user, db)
    return _today_review(db, user.id, goal.id, day or date.today())


@router.put("/goals/{goal_id}/daily-review", response_model=DailyReviewOut)
def upsert_daily_review(
    goal_id: int,
    payload: DailyReviewIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DailyReviewOut:
    goal = get_user_goal(goal_id, user, db)
    day_value = payload.day or date.today()
    row = db.scalar(
        select(DailyReview).where(
            DailyReview.user_id == user.id,
            DailyReview.goal_id == goal.id,
            DailyReview.day == day_value,
        )
    )
    now = datetime.utcnow()
    if row is None:
        row = DailyReview(
            user_id=user.id,
            goal_id=goal.id,
            day=day_value,
            created_at=now,
        )
        db.add(row)
    row.energy = payload.energy
    row.hard_note = payload.hard_note
    row.extra_learned = payload.extra_learned
    row.next_pace = payload.next_pace
    row.updated_at = now
    db.commit()
    db.refresh(row)
    cache.invalidate_dashboard(user.id, goal.id)
    return _daily_review_out(db, row)


@router.get("/skills")
def skills() -> dict:
    return {"skills": list_skills(), "count": len(list_skills())}


@router.get("/meta")
def meta() -> dict:
    ak_ok = bool(getattr(settings, "CLOUD_ACCESS_KEY", "") and getattr(settings, "CLOUD_SECRET_KEY", ""))
    obs_ok = bool(
        getattr(settings, "OBS_BUCKET", "")
        and getattr(settings, "OBS_ACCESS_KEY", "")
        and getattr(settings, "OBS_SECRET_KEY", "")
    )
    return {
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "llm_enabled": bool(settings.LLM_BASE_URL and settings.LLM_API_KEY),
        "llm_model": settings.LLM_MODEL if settings.LLM_API_KEY else None,
        "cache_backend": cache.backend,
        "skills": [skill["name"] for skill in list_skills()],
        # 仅在演示环境显式配置 DEMO_HINT 时才有值；商用部署默认为空，
        # 前端据此决定是否展示演示账号，避免明文密码进入生产页面。
        "demo_hint": settings.DEMO_HINT,
        # 只报告「是否已配置」，不探测、不返回主机或密钥，供登录页与顶栏如实展示华为云能力。
        "huawei_cloud": {
            "ocr": "configured" if ak_ok else "not_configured",
            "sis": "configured" if ak_ok else "not_configured",
            "obs": "configured" if obs_ok else "not_configured",
        },
    }


@router.get("/thread")
def read_thread(
    goal_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """全站顶栏读的那一处。和首页、聊天用的是同一批任务。"""
    if goal_id is not None:
        goal = get_user_goal(goal_id, user, db)
    else:
        goal = db.scalar(
            select(Goal).where(Goal.user_id == user.id).order_by(Goal.created_at.desc()).limit(1)
        )
    if goal is None:
        return {"state": "idle"}
    return current_thread(db, user, goal)


@router.get("/round")
def read_round(
    goal_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """一天一轮。上课、计时、做题、订正读的是同一次进度。"""
    if goal_id is not None:
        goal = get_user_goal(goal_id, user, db)
    else:
        goal = db.scalar(
            select(Goal).where(Goal.user_id == user.id).order_by(Goal.created_at.desc()).limit(1)
        )
    if goal is None:
        return {"phase": "idle", "steps": []}
    return today_round(db, user, goal)
