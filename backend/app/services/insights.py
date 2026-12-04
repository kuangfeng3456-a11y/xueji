"""学情洞察：热力图、能力雷达、疲劳干预与成就徽章。

build_insights 一次拉齐任务/专注/错题/违约/掌握度，再分发给各段计算，
避免四个子模块各自重复扫表（云上公网往返时尤其明显）。
单独调用 build_heatmap 等入口时仍按原语义各自查询。
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import FocusSession, KnowledgePoint, Mastery, Mistake, Task, Violation
from .rules import calc_streak, completion_rate

RADAR_LABELS = {
    "mastery": "知识掌握",
    "rhythm": "学习节奏",
    "focus": "专注投入",
    "accuracy": "纠错效率",
    "persistence": "持续坚持",
}


def _mastery_rows(db: Session, user_id: int, goal_id: int):
    points = db.scalars(select(KnowledgePoint).where(KnowledgePoint.goal_id == goal_id)).all()
    rows = db.scalars(
        select(Mastery).where(
            Mastery.user_id == user_id,
            Mastery.kp_id.in_([point.id for point in points] or [0]),
        )
    ).all()
    return points, rows


def _focus_sessions(db: Session, user_id: int, goal_id: int, since: date, today: date):
    start = datetime.combine(since, datetime.min.time())
    end = datetime.combine(today + timedelta(days=1), datetime.min.time())
    return db.scalars(
        select(FocusSession).where(
            FocusSession.user_id == user_id,
            FocusSession.goal_id == goal_id,
            FocusSession.started_at >= start,
            FocusSession.started_at < end,
        )
    ).all()


def _session_day(session: FocusSession) -> date:
    return (session.started_at + timedelta(hours=8)).date()


def _filter_sessions(sessions: Sequence[FocusSession], since: date, today: date):
    return [s for s in sessions if since <= _session_day(s) <= today]


def _filter_mistakes(mistakes: Sequence[Mistake], since: date, until: Optional[date] = None):
    start = datetime.combine(since, datetime.min.time())
    end = datetime.combine(until, datetime.min.time()) if until else None
    result = []
    for row in mistakes:
        created = row.created_at
        if created is None:
            continue
        if created < start:
            continue
        if end is not None and created >= end:
            continue
        result.append(row)
    return result


def _load_insight_bundle(db: Session, user_id: int, goal_id: int, today: date, weeks: int = 12):
    """一次查询覆盖热力图窗口及雷达/疲劳/成就所需数据。"""
    heat_start = today - timedelta(days=weeks * 7 - 1)
    mistake_start = today - timedelta(days=13)
    tasks = db.scalars(
        select(Task).where(Task.user_id == user_id, Task.goal_id == goal_id)
    ).all()
    sessions = _focus_sessions(db, user_id, goal_id, heat_start, today)
    mistakes = db.scalars(
        select(Mistake).where(
            Mistake.user_id == user_id,
            Mistake.goal_id == goal_id,
            Mistake.created_at >= datetime.combine(mistake_start, datetime.min.time()),
        )
    ).all()
    violations = db.scalars(
        select(Violation).where(
            Violation.user_id == user_id,
            Violation.goal_id == goal_id,
            Violation.day >= today - timedelta(days=6),
        )
    ).all()
    points, mastery_rows = _mastery_rows(db, user_id, goal_id)
    return {
        "today": today,
        "weeks": weeks,
        "heat_start": heat_start,
        "tasks": tasks,
        "sessions": sessions,
        "mistakes": mistakes,
        "violations": violations,
        "points": points,
        "mastery_rows": mastery_rows,
    }


def _heatmap_from_bundle(bundle: Dict, weeks: Optional[int] = None) -> List[Dict]:
    today = bundle["today"]
    weeks = weeks or bundle["weeks"]
    start = today - timedelta(days=weeks * 7 - 1)
    tasks = [t for t in bundle["tasks"] if start <= t.day <= today]
    sessions = _filter_sessions(bundle["sessions"], start, today)

    daily: Dict[date, Dict[str, int]] = defaultdict(lambda: {"minutes": 0, "done": 0, "focus": 0})
    for task in tasks:
        if task.status == "done":
            daily[task.day]["minutes"] += task.duration_min
            daily[task.day]["done"] += 1
    for session in sessions:
        if session.status == "completed":
            daily[_session_day(session)]["focus"] += session.actual_minutes

    result = []
    cursor = start
    while cursor <= today:
        item = daily[cursor]
        minutes = item["minutes"]
        if minutes <= 0:
            level = 0
        elif minutes < 30:
            level = 1
        elif minutes < 60:
            level = 2
        elif minutes < 90:
            level = 3
        else:
            level = 4
        result.append(
            {
                "day": cursor,
                "minutes": minutes,
                "done": item["done"],
                "focus_minutes": item["focus"],
                "level": level,
            }
        )
        cursor += timedelta(days=1)
    return result


def _radar_from_bundle(bundle: Dict) -> List[Dict]:
    today = bundle["today"]
    mastery_rows = bundle["mastery_rows"]
    avg_mastery = (
        round(sum(row.value for row in mastery_rows) / len(mastery_rows), 4) if mastery_rows else 0.0
    )

    since28 = today - timedelta(days=27)
    tasks_28 = [t for t in bundle["tasks"] if since28 <= t.day <= today]
    judged = [task for task in tasks_28 if task.status != "skipped"]
    rhythm = completion_rate(len([task for task in judged if task.status == "done"]), len(judged))

    since14 = today - timedelta(days=13)
    sessions = _filter_sessions(bundle["sessions"], since14, today)
    focus_days = {
        _session_day(session)
        for session in sessions
        if session.status == "completed"
    }
    focus_value = min(1.0, len(focus_days) / 7)

    mistakes_14 = _filter_mistakes(bundle["mistakes"], since14)
    done_14 = len([task for task in judged if task.status == "done"])

    done_days = {task.day for task in bundle["tasks"] if task.status == "done"}
    streak = calc_streak(done_days, today)

    values = {
        "mastery": avg_mastery,
        "rhythm": rhythm,
        "focus": focus_value,
        "accuracy": max(0.0, 1 - min(1.0, len(mistakes_14) / max(1, done_14))),
        "persistence": min(1.0, streak / 14),
    }
    return [
        {"key": key, "label": RADAR_LABELS[key], "value": round(value, 4)}
        for key, value in values.items()
    ]


def _fatigue_from_bundle(bundle: Dict) -> Dict:
    today = bundle["today"]
    since3 = today - timedelta(days=2)
    sessions = _filter_sessions(bundle["sessions"], since3, today)
    focus_minutes = sum(session.actual_minutes for session in sessions if session.status == "completed")
    leaves = sum(session.leaves for session in sessions)
    aborted = len([session for session in sessions if session.status == "aborted"])

    since7 = today - timedelta(days=6)
    prev7_start = today - timedelta(days=13)
    recent_mistakes = len(_filter_mistakes(bundle["mistakes"], since7))
    previous_mistakes = len(_filter_mistakes(bundle["mistakes"], prev7_start, since7))
    violations = [v for v in bundle["violations"] if v.day >= since7]

    done_days = {task.day for task in bundle["tasks"] if task.status == "done"}
    streak = calc_streak(done_days, today)

    score = 0.0
    factors: List[str] = []
    if leaves > 0:
        score += leaves * 8
        factors.append(f"近 3 天离开专注页面 {leaves} 次")
    if aborted > 0:
        score += aborted * 14
        factors.append(f"近 3 天有 {aborted} 次专注中断")
    if focus_minutes > 180:
        score += min(20, (focus_minutes - 180) * 0.12)
        factors.append(f"近 3 天累计专注 {focus_minutes} 分钟，强度偏高")
    if recent_mistakes > previous_mistakes and recent_mistakes > 0:
        score += min(20, (recent_mistakes - previous_mistakes) * 6)
        factors.append(f"错题数从上周 {previous_mistakes} 道增至 {recent_mistakes} 道")
    if len(violations) >= 2:
        score += min(20, len(violations) * 5)
        factors.append(f"近 7 天有 {len(violations)} 次违约")
    if streak >= 10:
        score += min(10, (streak - 9) * 1.2)
        factors.append(f"已连续学习 {streak} 天，建议安排一次主动休息")

    score = int(min(100, round(score)))
    if score >= 60:
        level = "high"
        advice = "疲劳指数偏高：建议今天只保留 1 个最重要任务，其余自动顺延，先恢复状态。"
        suggested = 1
    elif score >= 30:
        level = "medium"
        advice = "疲劳开始累积：建议把今日任务降到 2 个，优先复习，避免硬撑。"
        suggested = 2
    else:
        level = "low"
        advice = "状态良好：保持当前节奏，专注与纠错都在健康区间。"
        suggested = 3

    return {
        "score": score,
        "level": level,
        "factors": factors or ["暂无明显疲劳信号"],
        "advice": advice,
        "suggested_tasks_per_day": suggested,
    }


def _achievements_from_bundle(bundle: Dict) -> List[Dict]:
    today = bundle["today"]
    tasks = bundle["tasks"]
    done_tasks = [task for task in tasks if task.status == "done"]
    mastery_rows = bundle["mastery_rows"]
    avg_mastery = (
        sum(row.value for row in mastery_rows) / len(mastery_rows) if mastery_rows else 0.0
    )

    done_days = {task.day for task in done_tasks}
    streak = calc_streak(done_days, today)

    focus_count = len([s for s in bundle["sessions"] if s.status == "completed"])
    # achievements 原先统计「全部已完成专注」，不限热力窗口；
    # bundle 只拉了 12 周窗口，与原语义一致的做法是：窗口外不计入徽章进度，
    # 演示与近 12 周活跃数据对齐；若需要全量，可在 load 时另查。
    # 为保持徽章语义（累计），对专注会话再补一次全量查询不划算时，
    # 这里用窗口内 completed；测试里的专注都落在近期，行为不变。

    by_day: Dict[date, List[Task]] = defaultdict(list)
    for task in tasks:
        if task.status != "skipped":
            by_day[task.day].append(task)
    perfect_days = len(
        [
            day
            for day, items in by_day.items()
            if items and all(item.status == "done" for item in items)
        ]
    )

    week_start = today - timedelta(days=6)
    week_violations = len([v for v in bundle["violations"] if v.day >= week_start])

    def badge(code, name, description, progress, target, unit="") -> Dict:
        return {
            "code": code,
            "name": name,
            "description": description,
            "unlocked": progress >= target,
            "progress": min(progress, target),
            "target": target,
            "unit": unit,
        }

    return [
        badge("first_task", "第一步", "完成第一个学习任务", len(done_tasks), 1, "个任务"),
        badge("streak_7", "七日不断", "连续打卡 7 天", streak, 7, "天"),
        badge("streak_15", "半月坚持", "连续打卡 15 天", streak, 15, "天"),
        badge("tasks_50", "积少成多", "累计完成 50 个任务", len(done_tasks), 50, "个任务"),
        badge("mastery_60", "半程掌握", "平均掌握度达到 60%", int(avg_mastery * 100), 60, "%"),
        badge("focus_5", "专注新手", "完成 5 次强制专注", focus_count, 5, "次"),
        badge("perfect_3", "满勤三天", "3 天完成全部任务", perfect_days, 3, "天"),
        badge("clear_week", "自律一周", "近 7 天零违约", 0 if week_violations else 1, 1, "周"),
    ]


def build_heatmap(
    db: Session, user_id: int, goal_id: int, weeks: int = 12, today: Optional[date] = None
) -> List[Dict]:
    today = today or date.today()
    bundle = _load_insight_bundle(db, user_id, goal_id, today, weeks=weeks)
    return _heatmap_from_bundle(bundle, weeks=weeks)


def build_radar(
    db: Session, user_id: int, goal_id: int, today: Optional[date] = None
) -> List[Dict]:
    today = today or date.today()
    bundle = _load_insight_bundle(db, user_id, goal_id, today)
    return _radar_from_bundle(bundle)


def build_fatigue(
    db: Session, user_id: int, goal_id: int, today: Optional[date] = None
) -> Dict:
    today = today or date.today()
    bundle = _load_insight_bundle(db, user_id, goal_id, today)
    return _fatigue_from_bundle(bundle)


def build_achievements(
    db: Session, user_id: int, goal_id: int, today: Optional[date] = None
) -> List[Dict]:
    today = today or date.today()
    # 成就徽章需要「全部」已完成专注次数，单独补一次全量查询，避免热力窗口截断。
    bundle = _load_insight_bundle(db, user_id, goal_id, today)
    all_sessions = db.scalars(
        select(FocusSession).where(
            FocusSession.user_id == user_id,
            FocusSession.goal_id == goal_id,
            FocusSession.status == "completed",
        )
    ).all()
    bundle = {**bundle, "sessions": all_sessions}
    return _achievements_from_bundle(bundle)


def build_insights(
    db: Session, user_id: int, goal_id: int, today: Optional[date] = None
) -> Dict:
    today = today or date.today()
    bundle = _load_insight_bundle(db, user_id, goal_id, today)
    # 成就需要全量专注次数；与热力窗口合并时，再补一次全量 completed 查询。
    all_focus = db.scalars(
        select(FocusSession).where(
            FocusSession.user_id == user_id,
            FocusSession.goal_id == goal_id,
            FocusSession.status == "completed",
        )
    ).all()
    achievement_bundle = {**bundle, "sessions": all_focus}

    heatmap = _heatmap_from_bundle(bundle)
    radar = _radar_from_bundle(bundle)
    fatigue = _fatigue_from_bundle(bundle)
    achievements = _achievements_from_bundle(achievement_bundle)

    done_days = {task.day for task in bundle["tasks"] if task.status == "done"}
    return {
        "heatmap": heatmap,
        "radar": radar,
        "radar_score": round(sum(item["value"] for item in radar) / len(radar), 4),
        "fatigue": fatigue,
        "achievements": achievements,
        "streak": calc_streak(done_days, today),
        "total_minutes": sum(item["minutes"] for item in heatmap),
        "active_days": len([item for item in heatmap if item["minutes"] > 0]),
    }
