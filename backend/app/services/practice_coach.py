"""学迹原创的练习教练：今日轨迹组题、当场诊断、学以致用。

只使用用户今天真实留下的看课、计时、随堂测和练习记录，以及知识点树里已有的名称。
解释失败时走规则兜底，不编造课程内容，也不引入游戏化玩法。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    FocusSession,
    Goal,
    KnowledgePoint,
    Mistake,
    PracticeDailyItem,
    Task,
    User,
)
from .rules import classify_mistake


LESSON_TYPES = {"study", "lesson", "video"}


def _day_bounds(today: date) -> Tuple[datetime, datetime]:
    start = datetime.combine(today, datetime.min.time())
    return start, start + timedelta(days=1)


def _point_map(db: Session, goal_id: int) -> Dict[int, KnowledgePoint]:
    rows = db.scalars(select(KnowledgePoint).where(KnowledgePoint.goal_id == goal_id)).all()
    return {row.id: row for row in rows}


def _siblings(points: Dict[int, KnowledgePoint], point: KnowledgePoint) -> List[KnowledgePoint]:
    return [
        other
        for other in points.values()
        if other.id != point.id and other.parent_id and other.parent_id == point.parent_id
    ]


def today_trail(db: Session, user: User, goal: Goal, today: Optional[date] = None) -> Dict:
    """根据今天实际看过的课、专注时段和随堂测错题，整理出可组题的轨迹。"""
    today = today or date.today()
    start, end = _day_bounds(today)
    points = _point_map(db, goal.id)

    tasks = db.scalars(
        select(Task).where(
            Task.user_id == user.id,
            Task.goal_id == goal.id,
            Task.day == today,
            Task.status == "done",
        )
    ).all()
    sessions = db.scalars(
        select(FocusSession).where(
            FocusSession.user_id == user.id,
            FocusSession.goal_id == goal.id,
            FocusSession.status == "completed",
            FocusSession.started_at >= start,
            FocusSession.started_at < end,
        )
    ).all()
    mistakes = db.scalars(
        select(Mistake).where(
            Mistake.user_id == user.id,
            Mistake.goal_id == goal.id,
            Mistake.created_at >= start,
            Mistake.created_at < end,
        )
    ).all()
    practice_wrongs = db.scalars(
        select(PracticeDailyItem).where(
            PracticeDailyItem.user_id == user.id,
            PracticeDailyItem.goal_id == goal.id,
            PracticeDailyItem.day == today,
            PracticeDailyItem.wrong_count > 0,
        )
    ).all()

    task_map = {task.id: task for task in tasks}
    # 计时可能绑到今天任务；即使任务尚未出现在上面的 done 列表，也要从任务表取知识点
    focus_task_ids = [row.task_id for row in sessions if row.task_id]
    if focus_task_ids:
        for task in db.scalars(select(Task).where(Task.id.in_(focus_task_ids))).all():
            task_map.setdefault(task.id, task)

    buckets: Dict[int, dict] = {}

    def touch(kp_id: Optional[int], source: str, detail: str, weight: int) -> None:
        if not kp_id or kp_id not in points:
            return
        row = buckets.setdefault(
            kp_id,
            {
                "kp_id": kp_id,
                "title": points[kp_id].name,
                "parent": points[kp_id].parent_id,
                "sources": [],
                "details": [],
                "weight": 0,
            },
        )
        if source not in row["sources"]:
            row["sources"].append(source)
        if detail and detail not in row["details"]:
            row["details"].append(detail)
        row["weight"] += weight

    lesson_titles = []
    for task in tasks:
        if task.type in ("practice", "quiz", "review", "remedial", "speech"):
            source = "practice" if task.type in {"practice", "quiz", "review", "remedial"} else "speech"
            touch(task.kp_id, source, task.title, 2)
        else:
            lesson_titles.append(task.title)
            touch(task.kp_id, "lesson", task.title, 3)

    focus_minutes = 0
    for session in sessions:
        focus_minutes += int(session.actual_minutes or 0)
        task = task_map.get(session.task_id) if session.task_id else None
        if task is not None:
            touch(task.kp_id, "focus", f"计时 {session.actual_minutes} 分钟 · {task.title}", 4)

    wrong_titles = []
    for mistake in mistakes:
        name = points[mistake.kp_id].name if mistake.kp_id in points else (mistake.question or "")[:20]
        if name:
            wrong_titles.append(name)
        touch(mistake.kp_id, "quiz", f"随堂测：{(mistake.question or '')[:30]}", 8)

    for row in practice_wrongs:
        if row.item_type != "kp":
            continue
        try:
            kp_id = int((row.item_key or "").split(":")[-1])
        except ValueError:
            continue
        touch(kp_id, "practice", "练习里错过", 5)

    items = sorted(buckets.values(), key=lambda row: (-row["weight"], row["title"]))
    reason = _trail_reason(items, lesson_titles, focus_minutes, wrong_titles, len(tasks), len(sessions))
    return {
        "items": items,
        "kp_ids": [row["kp_id"] for row in items],
        "wrong_ids": [row["kp_id"] for row in items if "quiz" in row["sources"]],
        "focus_ids": [row["kp_id"] for row in items if "focus" in row["sources"]],
        "lesson_count": len([task for task in tasks if task.type not in ("practice", "quiz", "review", "remedial", "speech")]),
        "focus_minutes": int(focus_minutes),
        "focus_count": len(sessions),
        "quiz_wrong": len(mistakes),
        "empty": not items,
        "reason": reason,
        "day": today.isoformat(),
    }


def _trail_reason(
    items: List[dict],
    lesson_titles: Sequence[str],
    focus_minutes: int,
    wrong_titles: Sequence[str],
    task_done: int,
    focus_count: int,
) -> str:
    names = [row["title"] for row in items[:3]]
    if not items:
        if focus_minutes or task_done:
            return "今天有学习记录，但还没对上具体知识点。先按到期的条目练，练完再看轨迹。"
        return "今天还没有看课、计时或随堂测记录。先按到期的条目练，学过之后再来，这一轮就会跟着今天的轨迹走。"
    bits = []
    if lesson_titles:
        bits.append(f"看过「{'、'.join(lesson_titles[:2])}」")
    if focus_minutes:
        bits.append(f"计时 {focus_minutes} 分钟")
    if wrong_titles:
        bits.append(f"随堂测里「{'、'.join(list(dict.fromkeys(wrong_titles))[:2])}」还要补")
    lead = "，".join(bits) if bits else "今天留下了学习记录"
    focus_names = [row["title"] for row in items if "quiz" in row["sources"]][:2] or names[:2]
    return f"今天{lead}。这一轮先把「{'、'.join(focus_names)}」连上。"


def attach_trail(progress: dict, trail: Optional[dict]) -> dict:
    payload = dict(progress or {})
    trail = trail or {}
    payload["trail_reason"] = trail.get("reason") or ""
    payload["coach_line"] = trail.get("reason") or payload.get("coach_line") or ""
    payload["focus_minutes"] = int(trail.get("focus_minutes") or 0)
    payload["lesson_count"] = int(trail.get("lesson_count") or 0)
    payload["quiz_wrong"] = int(trail.get("quiz_wrong") or 0)
    payload["trail_empty"] = bool(trail.get("empty", True))
    return payload


def filter_today_items(pool: List[dict], trail: dict) -> List[dict]:
    kp_ids = set(trail.get("kp_ids") or [])
    if not kp_ids:
        return []
    wrong_ids = set(trail.get("wrong_ids") or [])
    focus_ids = set(trail.get("focus_ids") or [])
    picked = [item for item in pool if item.get("kp_id") in kp_ids]
    rank = {kp_id: index for index, kp_id in enumerate(trail.get("kp_ids") or [])}

    def key(item: dict):
        kp_id = item.get("kp_id")
        return (
            0 if kp_id in wrong_ids else 1,
            0 if kp_id in focus_ids else 1,
            rank.get(kp_id, 99),
            float(item.get("mastery") or 0.0),
            item.get("title") or "",
        )

    return sorted(picked, key=key)


def _user_answer(item: dict, *, chosen_key: Optional[str], typed: Optional[str], fuzzy: bool, remembered: Optional[bool]) -> str:
    if typed:
        return typed
    if chosen_key:
        for option in item.get("options") or []:
            if str(option.get("key") or "").upper() == str(chosen_key).upper():
                return str(option.get("text") or chosen_key)
        return chosen_key
    if fuzzy:
        return "有印象但不稳"
    if remembered is False:
        return "没想起来"
    return ""


def diagnose_attempt(
    item: dict,
    *,
    correct: bool,
    fuzzy: bool = False,
    chosen_key: Optional[str] = None,
    typed: Optional[str] = None,
    remembered: Optional[bool] = None,
    mode: str = "recall",
) -> Dict:
    """针对这一次作答给出具体对比和下一步，不含空话。"""
    title = str(item.get("title") or item.get("prompt") or "这道题")
    answer = str(item.get("answer") or item.get("spell_answer") or "").strip()
    user_ans = _user_answer(item, chosen_key=chosen_key, typed=typed, fuzzy=fuzzy, remembered=remembered)
    prompt = str(item.get("prompt") or title)
    if correct and not fuzzy:
        return {
            "ok": True,
            "category": "",
            "label": "",
            "contrast": "",
            "advice": "",
            "engine": "rule",
        }
    category, label, advice = classify_mistake(prompt, user_ans or "没想起来", answer)
    if chosen_key and answer:
        contrast = f"你选了「{user_ans}」，准确说法是「{answer}」。"
    elif typed:
        contrast = f"你写的是「{typed}」，应为「{answer or title}」。差在字形或完整术语，先对照再默写一次。"
    elif fuzzy:
        contrast = f"「{title}」你还不够稳。"
        if answer:
            contrast += f"先记住这一句：{answer}"
    else:
        contrast = f"这次没想起「{title}」。"
        if answer:
            contrast += f"可以先对照：{answer}"
    return {
        "ok": False,
        "category": category,
        "label": label,
        "contrast": contrast[:220],
        "advice": advice,
        "engine": "rule",
    }


def coach_after_answer(
    *,
    title: str,
    correct: bool,
    fuzzy: bool,
    counted: bool,
    newly: bool,
    streak: int,
    completed: int,
    target: int,
    diagnosis: Optional[dict] = None,
) -> str:
    if correct and not fuzzy:
        if streak >= 2:
            lead = f"连对 {streak} 题。"
        else:
            lead = "这题对了。"
        if newly:
            return f"{lead}「{title}」计入今日完成，现在是 {completed}/{target}。"
        if counted:
            return f"{lead}「{title}」今天已经计过一次，完成数还是 {completed}/{target}。"
        return f"{lead}对照提示或尚未独立作答，所以不计入今日完成，还是 {completed}/{target}。"
    if diagnosis and diagnosis.get("contrast"):
        tail = "下一题还围着这个点，马上用到情境里。"
        return f"{diagnosis['contrast']} {tail}"
    return f"「{title}」这次还没站住。看清差别后，下一题继续钉住它。"


def closing_line(recap: List[dict], daily: dict) -> str:
    judged = [row for row in recap if not row.get("skipped")]
    correct = sum(1 for row in judged if row.get("correct") and not row.get("fuzzy"))
    wrong = sum(1 for row in judged if row.get("correct") is False)
    missed = [row.get("title") for row in judged if row.get("correct") is False][:2]
    done = daily.get("completed") if daily else 0
    target = daily.get("target") if daily else 20
    if not judged:
        return f"这轮还没有作答。今日独立完成仍然是 {done}/{target}。"
    if missed:
        return f"这轮对 {correct}、要补 {wrong}。「{'、'.join(missed)}」还需要再见面。今日独立完成 {done}/{target}。"
    return f"这轮 {correct} 题都站住了。今日独立完成 {done}/{target}，趁热还可以再按今天的轨迹练一轮。"


def current_streak(results: Sequence[dict]) -> int:
    streak = 0
    for row in reversed(list(results)):
        if row.get("skipped"):
            continue
        if row.get("correct") and not row.get("fuzzy"):
            streak += 1
            continue
        break
    return streak


def build_apply_item(item: dict, pool: List[dict], points: Optional[Dict[int, KnowledgePoint]] = None) -> Optional[dict]:
    """把刚练过的知识点立刻变成一道短情境题，选项只使用已有名称或当场对照。"""
    kp_id = item.get("kp_id")
    title = str(item.get("title") or "").strip()
    if not title:
        return None
    parent = str(item.get("parent") or "").strip()
    parent_name = parent
    sibling_name = ""
    if points and kp_id:
        point = points.get(kp_id)
        if point is not None:
            if point.parent_id and point.parent_id in points:
                parent_name = points[point.parent_id].name
            others = _siblings(points, point)
            if others:
                sibling_name = others[0].name
    if not sibling_name:
        for other in pool:
            if other.get("kp_id") and other.get("kp_id") != kp_id and other.get("title"):
                if other.get("parent") == parent or not parent:
                    sibling_name = str(other.get("title"))
                    break
    example = str(item.get("example") or item.get("answer") or "").strip()
    if item.get("item_type") == "vocab" and example:
        prompt = f"刚过了「{title}」。下面哪一句才是它在句子里的用法？"
        wrong = f"{title} 在句子里可以随便替换成任何近义词，不必看语境。"
        correct = example
    elif sibling_name:
        prompt = f"刚过了「{title}」。如果要向同学讲清它怎么用，哪一句更准确？"
        correct = (
            f"「{title}」和「{sibling_name}」不是一回事"
            + (f"，它属于「{parent_name}」" if parent_name else "")
            + "，要用在对应的场景里。"
        )
        wrong = f"「{title}」就是「{sibling_name}」的另一种叫法，可以互换。"
    else:
        prompt = f"刚过了「{title}」。下面哪一句更接近学以致用？"
        correct = (
            f"先确认「{title}」的适用条件"
            + (f"（它属于「{parent_name}」）" if parent_name else "")
            + "，再放到具体场景里使用。"
        )
        wrong = f"「{title}」不必看前提条件，直接套用就行。"
    options = [
        {"key": "A", "text": correct},
        {"key": "B", "text": wrong},
    ]
    # 用标题做稳定交换，避免每轮选项位置完全固定，但结果可复算
    if sum(ord(ch) for ch in title) % 2:
        options = list(reversed(options))
        options[0]["key"], options[1]["key"] = "A", "B"
    correct_key = next(option["key"] for option in options if option["text"] == correct)
    key_suffix = "apply"
    item_type = item.get("item_type") or "kp"
    ref = item.get("ref") or (str(kp_id) if kp_id else title)
    return {
        "item_type": item_type,
        "item_key": f"{item_type}:{ref}:{key_suffix}",
        "ref": ref,
        "kp_id": kp_id,
        "title": title,
        "prompt": prompt,
        "answer": correct,
        "parent": parent_name or item.get("parent"),
        "mode": "choice_meaning",
        "kind": "apply",
        "options": options,
        "correct_key": correct_key,
        "starred": bool(item.get("starred")),
        "ever_missed": bool(item.get("ever_missed")),
        "due": True,
        "source_reason": "刚练过，立刻放到情境里用一次",
    }


def plan_next(
    *,
    current: dict,
    remaining: List[dict],
    pool: List[dict],
    correct: bool,
    fuzzy: bool,
    points: Optional[Dict[int, KnowledgePoint]] = None,
) -> Optional[dict]:
    """答错则钉住同一知识点；答对则立刻跟一道学以致用的短情境题。"""
    kp_id = current.get("kp_id")
    current_key = current.get("item_key")

    def is_apply(item: dict) -> bool:
        return item.get("kind") == "apply" or str(item.get("item_key") or "").endswith(":apply")

    if (not correct or fuzzy) and kp_id:
        for item in remaining:
            if item.get("item_key") == current_key:
                continue
            if item.get("kp_id") == kp_id:
                return item
        apply_item = build_apply_item(current, pool, points)
        if apply_item and apply_item["item_key"] not in {item.get("item_key") for item in remaining}:
            return apply_item
        return None
    if correct and not fuzzy and current.get("kind") != "apply":
        existing = next(
            (
                item
                for item in remaining
                if is_apply(item) and item.get("kp_id") == kp_id and item.get("item_key") != current_key
            ),
            None,
        )
        if existing:
            return existing
        return build_apply_item(current, pool, points)
    return None
