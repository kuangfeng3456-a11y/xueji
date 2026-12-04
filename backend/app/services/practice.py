"""练习闭环：分轮练习、当日独立完成、错项/收藏、自定义导入。

把《刘晓艳行动》里适合学迹的学习机制对齐到任务、知识点、词汇和日复盘，
不做游戏化换皮，也不照搬对方的词书或代码。
"""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime
from typing import Dict, List, Optional, Sequence, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    CustomPracticeEntry,
    Goal,
    KnowledgePoint,
    Mastery,
    PracticeDailyItem,
    PracticeMark,
    PracticeSession,
    ReviewCard,
    User,
)
from . import vocab as vocab_service
from .fsrs import (
    FsrsCard,
    counts_as_daily_complete,
    evidence_weight_for_mode,
    question_type_for_mode,
    rating_from_outcome,
    retrievability,
    schedule,
)
from .mastery_service import apply_answer
from .practice_coach import (
    attach_trail,
    coach_after_answer,
    closing_line,
    current_streak,
    diagnose_attempt,
    filter_today_items,
    plan_next,
    today_trail,
)
from .practice_teach import attach_teachback, open_teachback, teachback_progress
ROUND_SIZES = (5, 10, 15)
DEFAULT_DAILY_TARGET = 20
MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_IMPORT_ROWS = 12000
ITEM_TYPES = ("kp", "vocab", "custom")
MODES = ("prompt", "recall", "choice_meaning", "choice_term", "spell")
FILTERS = ("today", "due", "missed", "starred", "all")

def _goal_points(db: Session, goal_id: int) -> List[KnowledgePoint]:
    points = db.scalars(select(KnowledgePoint).where(KnowledgePoint.goal_id == goal_id)).all()
    parent_ids = {point.parent_id for point in points if point.parent_id}
    leaves = [point for point in points if point.id not in parent_ids]
    return leaves or list(points)



def _today(day: Optional[date] = None) -> date:
    return day or date.today()


def _item_key(item_type: str, raw: object) -> str:
    return f"{item_type}:{str(raw).strip()}"[:80]


def _split_key(item_key: str) -> Tuple[str, str]:
    if ":" in item_key:
        kind, rest = item_key.split(":", 1)
        if kind in ITEM_TYPES:
            return kind, rest
    return "kp", item_key


def get_or_create_mark(
    db: Session,
    user_id: int,
    goal_id: int,
    item_type: str,
    ref: str,
    kp_id: Optional[int] = None,
) -> PracticeMark:
    key = _item_key(item_type, ref)
    row = db.scalar(
        select(PracticeMark).where(
            PracticeMark.user_id == user_id,
            PracticeMark.goal_id == goal_id,
            PracticeMark.item_key == key,
        )
    )
    if row is None:
        row = PracticeMark(
            user_id=user_id,
            goal_id=goal_id,
            item_type=item_type,
            item_key=key,
            ref=str(ref)[:64],
            kp_id=kp_id,
            stability=0.0,
            difficulty=0.0,
        )
        db.add(row)
        db.flush()
    elif kp_id and not row.kp_id:
        row.kp_id = kp_id
    return row


def _card_from_mark(mark: PracticeMark) -> Optional[FsrsCard]:
    if not mark or not mark.reps:
        return FsrsCard()
    return FsrsCard(
        stability=float(mark.stability or 0.0),
        difficulty=float(mark.difficulty or 0.0),
        reps=int(mark.reps or 0),
        lapses=int(mark.lapses or 0),
        state=int(mark.state or 0),
        last_review=mark.last_review,
        scheduled_days=int(mark.scheduled_days or 0),
    )


def _apply_fsrs_to_mark(mark: PracticeMark, card: FsrsCard, next_day: date) -> None:
    mark.stability = card.stability
    mark.difficulty = card.difficulty
    mark.reps = card.reps
    mark.lapses = card.lapses
    mark.state = card.state
    mark.last_review = card.last_review
    mark.scheduled_days = card.scheduled_days
    mark.next_review = next_day


def _sync_review_card(
    db: Session,
    user_id: int,
    goal_id: int,
    kp_id: int,
    card: FsrsCard,
    next_day: date,
) -> ReviewCard:
    row = db.scalar(
        select(ReviewCard).where(ReviewCard.user_id == user_id, ReviewCard.kp_id == kp_id)
    )
    if row is None:
        row = ReviewCard(user_id=user_id, goal_id=goal_id, kp_id=kp_id)
        db.add(row)
        db.flush()
    row.stability = card.stability
    row.difficulty = min(1.0, max(0.0, (card.difficulty or 1.0) / 10.0))
    row.reps = card.reps
    row.lapses = card.lapses
    row.last_review = card.last_review
    row.next_review = next_day
    return row


def daily_progress(
    db: Session,
    user_id: int,
    goal_id: int,
    today: Optional[date] = None,
    target: int = DEFAULT_DAILY_TARGET,
) -> Dict:
    today = _today(today)
    completed = (
        db.scalar(
            select(func.count(PracticeDailyItem.id)).where(
                PracticeDailyItem.user_id == user_id,
                PracticeDailyItem.goal_id == goal_id,
                PracticeDailyItem.day == today,
                PracticeDailyItem.counted.is_(True),
            )
        )
        or 0
    )
    missed = (
        db.scalar(
            select(func.count(PracticeMark.id)).where(
                PracticeMark.user_id == user_id,
                PracticeMark.goal_id == goal_id,
                PracticeMark.ever_missed.is_(True),
            )
        )
        or 0
    )
    starred = (
        db.scalar(
            select(func.count(PracticeMark.id)).where(
                PracticeMark.user_id == user_id,
                PracticeMark.goal_id == goal_id,
                PracticeMark.starred.is_(True),
            )
        )
        or 0
    )
    due = (
        db.scalar(
            select(func.count(PracticeMark.id)).where(
                PracticeMark.user_id == user_id,
                PracticeMark.goal_id == goal_id,
                (PracticeMark.next_review.is_(None)) | (PracticeMark.next_review <= today),
            )
        )
        or 0
    )
    return {
        "completed": int(completed),
        "target": int(target or DEFAULT_DAILY_TARGET),
        "remaining": max(0, int(target or DEFAULT_DAILY_TARGET) - int(completed)),
        "missed": int(missed),
        "starred": int(starred),
        "due": int(due),
        "day": today.isoformat(),
    }


def set_star(
    db: Session,
    user: User,
    goal: Goal,
    item_type: str,
    ref: str,
    starred: bool,
    kp_id: Optional[int] = None,
) -> Dict:
    if item_type not in ITEM_TYPES:
        raise ValueError("不支持的练习条目类型")
    mark = get_or_create_mark(db, user.id, goal.id, item_type, ref, kp_id)
    mark.starred = bool(starred)
    mark.updated_at = datetime.utcnow()
    db.commit()
    return {
        "item_type": item_type,
        "item_key": mark.item_key,
        "starred": mark.starred,
        "ever_missed": bool(mark.ever_missed),
    }


def _count_today(
    db: Session,
    user_id: int,
    goal_id: int,
    item_key: str,
    today: date,
    *,
    correct: bool,
    mode: str,
    fuzzy: bool,
) -> Tuple[bool, PracticeDailyItem]:
    row = db.scalar(
        select(PracticeDailyItem).where(
            PracticeDailyItem.user_id == user_id,
            PracticeDailyItem.goal_id == goal_id,
            PracticeDailyItem.day == today,
            PracticeDailyItem.item_key == item_key,
        )
    )
    newly = False
    if row is None:
        row = PracticeDailyItem(
            user_id=user_id,
            goal_id=goal_id,
            day=today,
            item_key=item_key,
            item_type=item_key.split(":", 1)[0] if ":" in item_key else "kp",
            counted=False,
            wrong_count=0,
            mode=mode,
        )
        db.add(row)
        db.flush()
    if not correct or fuzzy:
        row.wrong_count = int(row.wrong_count or 0) + 1
    elif counts_as_daily_complete(mode, True, False) and not row.counted:
        row.counted = True
        row.first_correct_at = datetime.utcnow()
        row.mode = mode
        newly = True
    return newly, row


def record_attempt(
    db: Session,
    user: User,
    goal: Goal,
    item_type: str,
    ref: str,
    *,
    correct: bool,
    mode: str = "recall",
    fuzzy: bool = False,
    rating: Optional[int] = None,
    kp_id: Optional[int] = None,
    apply_mastery: bool = True,
    apply_schedule: bool = True,
    today: Optional[date] = None,
    commit: bool = True,
) -> Dict:
    """记录一次作答：错项永久留痕、FSRS 排期、当日独立完成只计一次。"""
    if item_type not in ITEM_TYPES:
        raise ValueError("不支持的练习条目类型")
    today = _today(today)
    mode = (mode or "recall").strip().lower()
    if mode not in {*MODES, "quiz", "independent", "flashcard", "prompt"}:
        raise ValueError("不支持的作答方式")
    if rating is None:
        rating = rating_from_outcome(mode, correct, fuzzy)
    rating = min(4, max(1, int(rating)))
    correct = bool(correct) and not fuzzy and rating > 1

    mark = get_or_create_mark(db, user.id, goal.id, item_type, ref, kp_id)
    if not correct:
        mark.ever_missed = True
        mark.miss_count = int(mark.miss_count or 0) + 1
        mark.last_missed_at = datetime.utcnow()
    mark.last_result = "fuzzy" if fuzzy else ("correct" if correct else "wrong")
    mark.last_mode = mode
    mark.updated_at = datetime.utcnow()

    retr = 1.0
    next_day = mark.next_review
    if apply_schedule:
        card, next_day, retr = schedule(_card_from_mark(mark), rating, today=today)
        _apply_fsrs_to_mark(mark, card, next_day)
        if item_type == "kp" and mark.kp_id:
            _sync_review_card(db, user.id, goal.id, mark.kp_id, card, next_day)

    mastery_value = None
    stage = None
    if apply_mastery and item_type == "kp" and (kp_id or mark.kp_id):
        point = db.get(KnowledgePoint, kp_id or mark.kp_id)
        if point is not None and point.goal_id == goal.id:
            record = apply_answer(
                db,
                user.id,
                point,
                correct=correct,
                day=today,
                question_type=question_type_for_mode(mode),
                evidence_weight=evidence_weight_for_mode(mode),
            )
            if apply_schedule and next_day is not None:
                record.next_review_at = next_day
            mastery_value = record.value
            stage = record.review_stage

    counted, daily_row = _count_today(
        db,
        user.id,
        goal.id,
        mark.item_key,
        today,
        correct=correct,
        mode=mode,
        fuzzy=fuzzy,
    )
    if commit:
        db.commit()
    else:
        db.flush()
    progress = daily_progress(db, user.id, goal.id, today)
    return {
        "item_type": item_type,
        "item_key": mark.item_key,
        "correct": correct,
        "fuzzy": fuzzy,
        "mode": mode,
        "rating": rating,
        "ever_missed": bool(mark.ever_missed),
        "starred": bool(mark.starred),
        "miss_count": int(mark.miss_count or 0),
        "counted_today": bool(daily_row.counted),
        "newly_counted": counted,
        "next_review_at": next_day,
        "stability_days": round(float(mark.stability or 0.0), 2),
        "retention_now": retr,
        "mastery": mastery_value,
        "stage": stage,
        "daily": progress,
    }


def record_quiz_items(
    db: Session,
    user: User,
    goal: Goal,
    items: Sequence[dict],
    today: Optional[date] = None,
) -> None:
    """随堂测结果接入错项标记与当日独立完成；掌握度已由判分更新，这里不再改。"""
    today = _today(today)
    seen = set()
    for item in items:
        kp_id = item.get("kp_id")
        if not kp_id or kp_id in seen:
            continue
        seen.add(kp_id)
        record_attempt(
            db,
            user,
            goal,
            "kp",
            str(kp_id),
            correct=bool(item.get("correct")),
            mode="quiz",
            kp_id=int(kp_id),
            apply_mastery=False,
            apply_schedule=True,
            today=today,
            commit=False,
        )
    db.commit()


def _kp_candidates(db: Session, user_id: int, goal_id: int) -> List[dict]:
    points = _goal_points(db, goal_id)
    if not points:
        return []
    ids = [point.id for point in points]
    mastery_map = {
        row.kp_id: row
        for row in db.scalars(select(Mastery).where(Mastery.user_id == user_id, Mastery.kp_id.in_(ids))).all()
    }
    review_map = {
        row.kp_id: row
        for row in db.scalars(
            select(ReviewCard).where(ReviewCard.user_id == user_id, ReviewCard.kp_id.in_(ids))
        ).all()
    }
    parent_names = {
        point.id: point.name
        for point in db.scalars(select(KnowledgePoint).where(KnowledgePoint.goal_id == goal_id)).all()
    }
    marks = {
        row.item_key: row
        for row in db.scalars(
            select(PracticeMark).where(
                PracticeMark.user_id == user_id,
                PracticeMark.goal_id == goal_id,
                PracticeMark.item_type == "kp",
            )
        ).all()
    }
    today = date.today()
    cards = []
    for point in points:
        record = mastery_map.get(point.id)
        review = review_map.get(point.id)
        mark = marks.get(_item_key("kp", point.id))
        mastery = record.value if record else 0.0
        next_review = (
            (mark.next_review if mark and mark.next_review else None)
            or (review.next_review if review and review.next_review else None)
            or (record.next_review_at if record else None)
        )
        due = next_review is None or next_review <= today
        cards.append(
            {
                "item_type": "kp",
                "item_key": _item_key("kp", point.id),
                "ref": str(point.id),
                "kp_id": point.id,
                "title": point.name,
                "prompt": point.name,
                "answer": parent_names.get(point.parent_id) or "请回忆这个知识点的定义、条件与用法。",
                "parent": parent_names.get(point.parent_id) if point.parent_id else None,
                "mastery": round(mastery, 4),
                "weight": point.weight,
                "next_review_at": next_review,
                "due": due,
                "starred": bool(mark.starred) if mark else False,
                "ever_missed": bool(mark.ever_missed) if mark else False,
                "miss_count": int(mark.miss_count or 0) if mark else 0,
            }
        )
    return cards


def _vocab_candidates(db: Session, goal: Goal, kp_id: Optional[int] = None) -> List[dict]:
    if kp_id:
        point = db.get(KnowledgePoint, kp_id)
        points = [point] if point and point.goal_id == goal.id else []
    else:
        points = list(db.scalars(select(KnowledgePoint).where(KnowledgePoint.goal_id == goal.id)).all())
    words = []
    seen = set()
    for point in points:
        if point is None:
            continue
        for deck in vocab_service._point_decks(db, point):
            for item in deck.get("words") or []:
                word = str(item.get("word") or "").strip()
                if not word or word.lower() in seen:
                    continue
                seen.add(word.lower())
                words.append(
                    {
                        "item_type": "vocab",
                        "item_key": _item_key("vocab", word),
                        "ref": word,
                        "kp_id": point.id,
                        "title": word,
                        "prompt": word,
                        "answer": item.get("meaning") or "",
                        "phonetic": item.get("phonetic") or "",
                        "pos": item.get("pos") or "",
                        "example": item.get("example") or "",
                        "example_cn": item.get("example_cn") or "",
                        "parent": point.name,
                    }
                )
    return words


def _custom_candidates(db: Session, user_id: int, goal_id: int) -> List[dict]:
    rows = db.scalars(
        select(CustomPracticeEntry)
        .where(CustomPracticeEntry.user_id == user_id, CustomPracticeEntry.goal_id == goal_id)
        .order_by(CustomPracticeEntry.id.asc())
    ).all()
    items = []
    for row in rows:
        items.append(
            {
                "item_type": "custom",
                "item_key": _item_key("custom", row.id),
                "ref": str(row.id),
                "kp_id": None,
                "title": row.term,
                "prompt": row.term,
                "answer": row.meaning,
                "example": row.example or "",
                "parent": row.source_name or "自定义",
            }
        )
    return items


def _annotate_marks(db: Session, user_id: int, goal_id: int, items: List[dict]) -> List[dict]:
    if not items:
        return items
    keys = [item["item_key"] for item in items]
    marks = {
        row.item_key: row
        for row in db.scalars(
            select(PracticeMark).where(
                PracticeMark.user_id == user_id,
                PracticeMark.goal_id == goal_id,
                PracticeMark.item_key.in_(keys),
            )
        ).all()
    }
    today = date.today()
    for item in items:
        mark = marks.get(item["item_key"])
        if not mark:
            item.setdefault("starred", False)
            item.setdefault("ever_missed", False)
            item.setdefault("miss_count", 0)
            item.setdefault("due", True)
            item.setdefault("next_review_at", None)
            item["mastery"] = item.get("mastery", 0.0)
            continue
        item["starred"] = bool(mark.starred)
        item["ever_missed"] = bool(mark.ever_missed)
        item["miss_count"] = int(mark.miss_count or 0)
        item["next_review_at"] = mark.next_review or item.get("next_review_at")
        item["due"] = mark.next_review is None or mark.next_review <= today
        item["stability_days"] = round(float(mark.stability or 0.0), 2)
        if mark.last_review and mark.stability:
            elapsed = max(0, (today - mark.last_review.date()).days)
            item["retention_now"] = retrievability(elapsed, mark.stability)
    return items


def _with_trail(db: Session, user: User, goal: Goal, progress: dict, today: Optional[date] = None) -> Tuple[dict, dict]:
    trail = today_trail(db, user, goal, today)
    progress = attach_trail(progress, trail)
    progress = attach_teachback(progress, teachback_progress(db, user.id, goal.id, today))
    return progress, trail


def _filter_items(items: List[dict], filter_key: str) -> List[dict]:
    if filter_key == "missed":
        return [item for item in items if item.get("ever_missed")]
    if filter_key == "starred":
        return [item for item in items if item.get("starred")]
    if filter_key == "due":
        due = [item for item in items if item.get("due")]
        return due or items
    return items


def _sort_items(items: List[dict]) -> List[dict]:
    def key(item: dict):
        return (
            0 if item.get("due") else 1,
            0 if item.get("ever_missed") and item.get("due") else 1,
            float(item.get("mastery") or 0.0),
            -int(item.get("miss_count") or 0),
            item.get("title") or "",
        )

    return sorted(items, key=key)


def _choice_options(item: dict, pool: List[dict], mode: str, count: int = 4) -> Tuple[List[dict], str, str]:
    if mode == "choice_term":
        stem_key, option_key = "answer", "title"
    else:
        stem_key, option_key = "title", "answer"
    correct = str(item.get(option_key) or "").strip()
    distractors = []
    seen = {correct.lower()}
    for other in pool:
        text = str(other.get(option_key) or "").strip()
        if not text or text.lower() in seen or other.get("item_key") == item.get("item_key"):
            continue
        seen.add(text.lower())
        distractors.append(text)
        if len(distractors) >= 8:
            break
    # 稳定抽样：用条目 key 做偏移，避免同一轮选项乱跳又不必引入随机种子依赖
    offset = sum(ord(ch) for ch in item.get("item_key") or "") % (len(distractors) or 1)
    rotated = distractors[offset:] + distractors[:offset]
    picked = rotated[: max(0, count - 1)]
    options = [correct] + picked
    order = [(sum(ord(ch) for ch in (item.get("item_key") or "") + text) % 97, text) for text in options]
    order.sort(key=lambda pair: pair[0])
    payload = []
    correct_key = "A"
    for index, (_, text) in enumerate(order):
        key = chr(ord("A") + index)
        payload.append({"key": key, "text": text})
        if text == correct:
            correct_key = key
    prompt = item.get(stem_key) or item.get("prompt")
    return payload, correct_key, prompt


def _prepare_for_mode(items: List[dict], mode: str, pool: List[dict]) -> List[dict]:
    prepared = []
    for item in items:
        row = dict(item)
        row["mode"] = mode
        if mode in {"choice_meaning", "choice_term"}:
            options, correct_key, prompt = _choice_options(row, pool, mode)
            row["options"] = options
            row["correct_key"] = correct_key
            row["prompt"] = prompt
        elif mode == "spell":
            row["prompt"] = row.get("answer") or row.get("prompt")
            row["spell_answer"] = row.get("title") or row.get("ref")
        prepared.append(row)
    return prepared


def start_session(
    db: Session,
    user: User,
    goal: Goal,
    *,
    round_size: int = 10,
    mode: str = "recall",
    filter_key: str = "due",
    item_types: Optional[Sequence[str]] = None,
    kp_id: Optional[int] = None,
    today: Optional[date] = None,
) -> Dict:
    if int(round_size) not in ROUND_SIZES:
        raise ValueError("每轮只能选 5、10 或 15 项")
    mode = (mode or "recall").strip().lower()
    if mode not in MODES:
        raise ValueError("不支持的练习方式")
    filter_key = (filter_key or "due").strip().lower()
    if filter_key not in FILTERS:
        raise ValueError("不支持的筛选条件")
    types = list(item_types or ("kp", "vocab", "custom"))
    for kind in types:
        if kind not in ITEM_TYPES:
            raise ValueError("不支持的练习条目类型")

    pool: List[dict] = []
    if "kp" in types and not kp_id:
        pool.extend(_kp_candidates(db, user.id, goal.id))
    if "kp" in types and kp_id:
        pool.extend([item for item in _kp_candidates(db, user.id, goal.id) if item.get("kp_id") == kp_id])
    if "vocab" in types:
        pool.extend(_vocab_candidates(db, goal, kp_id=kp_id))
    if "custom" in types:
        pool.extend(_custom_candidates(db, user.id, goal.id))
    pool = _annotate_marks(db, user.id, goal.id, pool)
    trail = today_trail(db, user, goal, today)
    fallback = False
    if filter_key == "today":
        selected = filter_today_items(pool, trail)
        if not selected:
            fallback = True
            selected = _sort_items(_filter_items(pool, "due"))[: int(round_size)]
        else:
            selected = selected[: int(round_size)]
        reasons = {
            row["kp_id"]: "；".join(row.get("details") or []) or "今天学过的内容"
            for row in trail.get("items") or []
        }
        for item in selected:
            if item.get("kp_id") in reasons:
                item["source_reason"] = reasons[item["kp_id"]]
    else:
        selected = _sort_items(_filter_items(pool, filter_key))[: int(round_size)]
    items = _prepare_for_mode(selected, mode, pool)

    session = PracticeSession(
        user_id=user.id,
        goal_id=goal.id,
        round_size=int(round_size),
        mode=mode,
        filter_key=filter_key,
        item_types=",".join(types),
        items_json=json.dumps(items, ensure_ascii=False, default=str),
        results_json="[]",
        daily_before=daily_progress(db, user.id, goal.id, today)["completed"],
        started_at=datetime.utcnow(),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    progress, trail = _with_trail(db, user, goal, daily_progress(db, user.id, goal.id, today), today)
    coach_line = (trail.get("reason") or "") if filter_key == "today" else ""
    return {
        "session_id": session.id,
        "round_size": session.round_size,
        "mode": mode,
        "filter": filter_key,
        "items": items,
        "total": len(items),
        "daily": progress,
        "trail": {
            "reason": trail.get("reason") or "",
            "empty": bool(trail.get("empty")),
            "fallback": fallback,
            "lesson_count": int(trail.get("lesson_count") or 0),
            "focus_minutes": int(trail.get("focus_minutes") or 0),
            "quiz_wrong": int(trail.get("quiz_wrong") or 0),
        },
        "coach_line": coach_line,
    }


def _load_session(db: Session, user: User, goal: Goal, session_id: int) -> PracticeSession:
    session = db.get(PracticeSession, session_id)
    if session is None or session.user_id != user.id or session.goal_id != goal.id:
        raise ValueError("练习轮次不存在")
    return session


def _session_items(session: PracticeSession) -> List[dict]:
    try:
        data = json.loads(session.items_json or "[]")
    except json.JSONDecodeError:
        data = []
    return data if isinstance(data, list) else []


def _session_results(session: PracticeSession) -> List[dict]:
    try:
        data = json.loads(session.results_json or "[]")
    except json.JSONDecodeError:
        data = []
    return data if isinstance(data, list) else []


def _normalize_spell(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).lower()


def answer_session_item(
    db: Session,
    user: User,
    goal: Goal,
    session_id: int,
    item_key: str,
    *,
    remembered: Optional[bool] = None,
    chosen_key: Optional[str] = None,
    typed: Optional[str] = None,
    fuzzy: bool = False,
) -> Dict:
    session = _load_session(db, user, goal, session_id)
    if session.finished_at is not None:
        raise ValueError("这轮已经结束")
    items_list = _session_items(session)
    items = {item.get("item_key"): item for item in items_list}
    item = items.get(item_key)
    if item is None:
        raise ValueError("本轮没有这个条目")
    mode = (item.get("mode") or session.mode or "recall").strip().lower()
    correct = False
    if mode in {"choice_meaning", "choice_term"}:
        correct = (chosen_key or "").upper() == str(item.get("correct_key") or "").upper()
    elif mode == "spell":
        expected = _normalize_spell(item.get("spell_answer") or item.get("title") or item.get("ref"))
        correct = bool(expected) and _normalize_spell(typed or "") == expected
    else:
        if remembered is None:
            raise ValueError("请先判断是否回忆起来")
        correct = bool(remembered)

    is_apply = item.get("kind") == "apply" or str(item.get("item_key") or "").endswith(":apply")
    result = record_attempt(
        db,
        user,
        goal,
        item["item_type"],
        item.get("ref") or _split_key(item_key)[1],
        correct=correct,
        mode=mode,
        fuzzy=fuzzy and mode in {"prompt", "recall"},
        kp_id=item.get("kp_id"),
        apply_mastery=item.get("item_type") == "kp" and not is_apply,
        apply_schedule=not is_apply,
        commit=False,
    )
    recap = {
        "item_key": item_key,
        "item_type": item["item_type"],
        "title": item.get("title"),
        "prompt": item.get("prompt"),
        "answer": item.get("answer"),
        "correct": result["correct"],
        "fuzzy": fuzzy,
        "mode": mode,
        "kind": item.get("kind") or "",
        "rating": result["rating"],
        "ever_missed": result["ever_missed"],
        "starred": result["starred"],
        "counted_today": result["counted_today"],
        "newly_counted": result["newly_counted"],
        "next_review_at": result["next_review_at"].isoformat() if result["next_review_at"] else None,
        "mastery": result["mastery"],
        "chosen_key": chosen_key,
        "typed": typed or "",
    }
    results = [row for row in _session_results(session) if row.get("item_key") != item_key]
    results.append(recap)
    session.results_json = json.dumps(results, ensure_ascii=False, default=str)
    diagnosis = diagnose_attempt(
        item,
        correct=result["correct"],
        fuzzy=fuzzy,
        chosen_key=chosen_key,
        typed=typed,
        remembered=remembered,
        mode=mode,
    )
    streak = current_streak(results)
    progress = result.get("daily") or daily_progress(db, user.id, goal.id)
    coach_line = coach_after_answer(
        title=str(item.get("title") or ""),
        correct=result["correct"],
        fuzzy=fuzzy,
        counted=bool(result.get("counted_today")),
        newly=bool(result.get("newly_counted")),
        streak=streak,
        completed=progress["completed"],
        target=progress["target"],
        diagnosis=diagnosis,
    )
    queue_next = None
    points = {point.id: point for point in _goal_points(db, goal.id)} if session.filter_key == "today" else {}
    if session.filter_key == "today":
        answered_keys = {row.get("item_key") for row in results}
        remaining = [row for row in items_list if row.get("item_key") not in answered_keys]
        queue_next = plan_next(
            current=item,
            remaining=remaining,
            pool=items_list,
            correct=result["correct"],
            fuzzy=fuzzy,
            points=points,
        )
        if queue_next and queue_next.get("item_key") != item_key:
            items_list = [row for row in items_list if row.get("item_key") != queue_next.get("item_key")]
            current_idx = next(index for index, row in enumerate(items_list) if row.get("item_key") == item_key)
            items_list[current_idx + 1:current_idx + 1] = [queue_next]
            session.items_json = json.dumps(items_list, ensure_ascii=False, default=str)
    teachback = open_teachback(
        db,
        user,
        goal,
        session,
        item,
        mode=mode,
        correct=result["correct"],
        points=points or None,
        pool=items_list,
    )
    if teachback and isinstance(progress, dict):
        progress = attach_teachback(progress, teachback_progress(db, user.id, goal.id))
    db.commit()
    return {
        **result,
        "recap": recap,
        "answered": len(results),
        "total": len(items_list),
        "daily": progress,
        "diagnosis": diagnosis,
        "streak": streak,
        "coach_line": coach_line,
        "queue_next": queue_next,
        "items": items_list,
        "teachback": teachback,
    }



def _rollup_vocab_mastery(db: Session, user: User, goal: Goal, items: List[dict], results: List[dict], mode: str) -> None:
    """词汇一轮结束后，按该知识点本轮正确率汇总更新掌握度。"""
    by_key = {item.get("item_key"): item for item in items}
    buckets = {}
    for row in results:
        if row.get("skipped"):
            continue
        item = by_key.get(row.get("item_key")) or {}
        if item.get("item_type") not in {"vocab", "custom"}:
            continue
        kp_id = item.get("kp_id")
        if not kp_id:
            continue
        buckets.setdefault(int(kp_id), []).append(bool(row.get("correct")))
    for kp_id, outcomes in buckets.items():
        if not outcomes:
            continue
        rate = sum(1 for ok in outcomes if ok) / len(outcomes)
        record_attempt(
            db,
            user,
            goal,
            "kp",
            str(kp_id),
            correct=rate >= 0.6,
            mode=mode if mode in {"recall", "choice_meaning", "choice_term", "spell"} else "recall",
            fuzzy=0.3 <= rate < 0.6,
            kp_id=kp_id,
            apply_mastery=True,
            apply_schedule=True,
            commit=False,
        )


def finish_session(db: Session, user: User, goal: Goal, session_id: int) -> Dict:
    session = _load_session(db, user, goal, session_id)
    items = _session_items(session)
    results = _session_results(session)
    answered_keys = {row.get("item_key") for row in results}
    # 未作答的条目仍进入回顾，方便对照本轮全部项目
    for item in items:
        if item.get("item_key") in answered_keys:
            continue
        results.append(
            {
                "item_key": item.get("item_key"),
                "item_type": item.get("item_type"),
                "title": item.get("title"),
                "prompt": item.get("prompt"),
                "answer": item.get("answer"),
                "correct": None,
                "skipped": True,
                "ever_missed": bool(item.get("ever_missed")),
                "starred": bool(item.get("starred")),
                "counted_today": False,
                "newly_counted": False,
                "next_review_at": item.get("next_review_at").isoformat()
                if hasattr(item.get("next_review_at"), "isoformat")
                else item.get("next_review_at"),
            }
        )
    session.results_json = json.dumps(results, ensure_ascii=False, default=str)
    session.finished_at = datetime.utcnow()
    _rollup_vocab_mastery(db, user, goal, items, results, session.mode)
    progress, trail = _with_trail(db, user, goal, daily_progress(db, user.id, goal.id))
    session.daily_after = progress["completed"]
    db.commit()
    judged = [row for row in results if row.get("skipped") is not True]
    correct = sum(1 for row in judged if row.get("correct"))
    return {
        "session_id": session.id,
        "mode": session.mode,
        "round_size": session.round_size,
        "items": results,
        "answered": len(judged),
        "correct": correct,
        "wrong": sum(1 for row in judged if row.get("correct") is False),
        "skipped": sum(1 for row in results if row.get("skipped")),
        "newly_counted": sum(1 for row in results if row.get("newly_counted")),
        "daily": progress,
        "daily_before": session.daily_before,
        "trail": {
            "reason": trail.get("reason") or "",
            "empty": bool(trail.get("empty")),
            "lesson_count": int(trail.get("lesson_count") or 0),
            "focus_minutes": int(trail.get("focus_minutes") or 0),
            "quiz_wrong": int(trail.get("quiz_wrong") or 0),
        },
        "coach_line": closing_line(results, progress),
    }


def status(db: Session, user: User, goal: Goal, today: Optional[date] = None) -> Dict:
    progress, trail = _with_trail(db, user, goal, daily_progress(db, user.id, goal.id, today), today)
    custom_count = (
        db.scalar(
            select(func.count(CustomPracticeEntry.id)).where(
                CustomPracticeEntry.user_id == user.id,
                CustomPracticeEntry.goal_id == goal.id,
            )
        )
        or 0
    )
    return {
        "daily": progress,
        "trail": {
            "reason": trail.get("reason") or "",
            "empty": bool(trail.get("empty")),
            "lesson_count": int(trail.get("lesson_count") or 0),
            "focus_minutes": int(trail.get("focus_minutes") or 0),
            "quiz_wrong": int(trail.get("quiz_wrong") or 0),
        },
        "coach_line": progress.get("coach_line") or trail.get("reason") or "",
        "round_sizes": list(ROUND_SIZES),
        "modes": [
            {"key": "recall", "label": "先回忆再核对", "counts": True},
            {"key": "prompt", "label": "看提示后判断", "counts": False},
            {"key": "choice_meaning", "label": "看术语选释义", "counts": True},
            {"key": "choice_term", "label": "看释义选术语", "counts": True},
            {"key": "spell", "label": "根据释义写出术语", "counts": True},
        ],
        "filters": list(FILTERS),
        "custom_count": int(custom_count),
        "default_target": DEFAULT_DAILY_TARGET,
    }


def _parse_import_rows(filename: str, raw: bytes) -> Tuple[str, List[dict]]:
    if len(raw) > MAX_IMPORT_BYTES:
        raise ValueError("文件不能超过 2 MB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("请使用 UTF-8 编码的 TXT、CSV 或 JSON") from exc
    name = (filename or "").lower()
    rows: List[dict] = []

    def push(term: object, meaning: object, example: object = "") -> None:
        word = str(term or "").strip()
        sense = str(meaning or "").strip()
        if word and sense:
            rows.append({"term": word[:128], "meaning": sense[:500], "example": str(example or "").strip()[:500]})

    if name.endswith(".json") or text.lstrip().startswith(("{", "[")):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError("JSON 无法解析") from exc
        if isinstance(payload, dict):
            payload = payload.get("items") or payload.get("words") or payload.get("entries") or []
        if not isinstance(payload, list):
            raise ValueError("JSON 需要是对象数组")
        for item in payload:
            if isinstance(item, dict):
                push(
                    item.get("term") or item.get("word") or item.get("front") or item.get("prompt"),
                    item.get("meaning") or item.get("definition") or item.get("back") or item.get("answer"),
                    item.get("example") or item.get("note") or "",
                )
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                push(item[0], item[1], item[2] if len(item) > 2 else "")
    else:
        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t|;，") if sample.strip() else csv.excel
        except csv.Error:
            dialect = csv.excel_tab if "\t" in sample else csv.excel
        reader = csv.reader(io.StringIO(text), dialect)
        records = list(reader)
        start = 0
        if records:
            head = [cell.strip().lower() for cell in records[0]]
            if any(token in head for token in ("term", "word", "front", "术语", "单词", "meaning", "释义")):
                start = 1
                index = {name: i for i, name in enumerate(head)}

                def col(*aliases: str) -> Optional[int]:
                    for alias in aliases:
                        if alias in index:
                            return index[alias]
                    return None

                term_i = col("term", "word", "front", "术语", "单词", "prompt")
                meaning_i = col("meaning", "definition", "back", "释义", "answer", "中文")
                example_i = col("example", "note", "例句", "备注")
                for record in records[start:]:
                    term = record[term_i] if term_i is not None and term_i < len(record) else (record[0] if record else "")
                    meaning = (
                        record[meaning_i]
                        if meaning_i is not None and meaning_i < len(record)
                        else (record[1] if len(record) > 1 else "")
                    )
                    example = record[example_i] if example_i is not None and example_i < len(record) else ""
                    push(term, meaning, example)
                records = []
        for record in records[start:]:
            if not record:
                continue
            if len(record) == 1 and ("|" in record[0] or "\t" in record[0] or "：" in record[0] or ":" in record[0]):
                chunk = re.split(r"[|\t]|：|:", record[0], maxsplit=1)
                push(chunk[0], chunk[1] if len(chunk) > 1 else "")
            elif len(record) >= 2:
                push(record[0], record[1], record[2] if len(record) > 2 else "")
    if len(rows) > MAX_IMPORT_ROWS:
        raise ValueError(f"单次最多导入 {MAX_IMPORT_ROWS} 条")
    if not rows:
        raise ValueError("没有读到有效条目，请至少提供术语和释义")
    return text, rows


def import_entries(
    db: Session,
    user: User,
    goal: Goal,
    filename: str,
    raw: bytes,
    source_name: str = "",
) -> Dict:
    _, rows = _parse_import_rows(filename, raw)
    source = (source_name or filename or "自定义练习").strip()[:64]
    existing = {
        (row.term.lower(), row.meaning.lower()): row
        for row in db.scalars(
            select(CustomPracticeEntry).where(
                CustomPracticeEntry.user_id == user.id,
                CustomPracticeEntry.goal_id == goal.id,
            )
        ).all()
    }
    created = 0
    for item in rows:
        key = (item["term"].lower(), item["meaning"].lower())
        if key in existing:
            continue
        entry = CustomPracticeEntry(
            user_id=user.id,
            goal_id=goal.id,
            term=item["term"],
            meaning=item["meaning"],
            example=item["example"],
            source_name=source,
        )
        db.add(entry)
        existing[key] = entry
        created += 1
    db.commit()
    total = (
        db.scalar(
            select(func.count(CustomPracticeEntry.id)).where(
                CustomPracticeEntry.user_id == user.id,
                CustomPracticeEntry.goal_id == goal.id,
            )
        )
        or 0
    )
    return {"created": created, "skipped": len(rows) - created, "total": int(total), "source_name": source}


def list_custom_entries(db: Session, user: User, goal: Goal, limit: int = 50) -> Dict:
    total = (
        db.scalar(
            select(func.count(CustomPracticeEntry.id)).where(
                CustomPracticeEntry.user_id == user.id,
                CustomPracticeEntry.goal_id == goal.id,
            )
        )
        or 0
    )
    rows = db.scalars(
        select(CustomPracticeEntry)
        .where(CustomPracticeEntry.user_id == user.id, CustomPracticeEntry.goal_id == goal.id)
        .order_by(CustomPracticeEntry.id.desc())
        .limit(max(1, min(int(limit), 200)))
    ).all()
    return {
        "total": int(total),
        "items": [
            {
                "id": row.id,
                "term": row.term,
                "meaning": row.meaning,
                "example": row.example,
                "source_name": row.source_name,
            }
            for row in rows
        ],
    }

