"""FSRS-4.5 间隔重复算法（公开算法的独立实现）。

用于学迹练习条目的复习排期。评分：1 忘记 / 2 吃力 / 3 回忆出 / 4 很轻松。
实现依据公开的 FSRS-4.5 公式，不依赖第三方运行时库，也不复制任何商业产品代码。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from math import exp
from typing import Optional, Tuple

# FSRS-4.5 默认参数（公开基准）
DEFAULT_W: Tuple[float, ...] = (
    0.4072,
    1.1829,
    3.1262,
    15.4722,
    7.2102,
    0.5316,
    1.0651,
    0.1544,
    1.8342,
    0.1197,
    1.2478,
    2.0185,
    0.0907,
    0.3204,
    2.1931,
    0.2006,
    2.7506,
)

DECAY = -0.5
FACTOR = 19.0 / 81.0  # 使得 R(t=S) = 0.9
MIN_STABILITY = 0.1


@dataclass
class FsrsCard:
    stability: float = 0.0
    difficulty: float = 0.0
    reps: int = 0
    lapses: int = 0
    state: int = 0  # 0 新 / 1 学习 / 2 复习 / 3 重新学习
    last_review: Optional[datetime] = None
    scheduled_days: int = 0


def clamp_difficulty(value: float) -> float:
    return min(10.0, max(1.0, value))


def retrievability(elapsed_days: float, stability: float) -> float:
    stability = max(stability, MIN_STABILITY)
    return (1.0 + FACTOR * max(elapsed_days, 0.0) / stability) ** DECAY


def init_stability(rating: int, w: Tuple[float, ...] = DEFAULT_W) -> float:
    rating = min(4, max(1, int(rating)))
    return max(MIN_STABILITY, float(w[rating - 1]))


def init_difficulty(rating: int, w: Tuple[float, ...] = DEFAULT_W) -> float:
    rating = min(4, max(1, int(rating)))
    return clamp_difficulty(w[4] - exp(w[5] * (rating - 1)) + 1.0)


def next_difficulty(difficulty: float, rating: int, w: Tuple[float, ...] = DEFAULT_W) -> float:
    rating = min(4, max(1, int(rating)))
    delta = difficulty - w[6] * (rating - 3)
    mean_reversion = w[7] * init_difficulty(3, w) + (1.0 - w[7]) * delta
    return clamp_difficulty(mean_reversion)


def next_stability_success(
    difficulty: float,
    stability: float,
    retr: float,
    rating: int,
    w: Tuple[float, ...] = DEFAULT_W,
) -> float:
    hard_penalty = w[15] if rating == 2 else 1.0
    easy_bonus = w[16] if rating == 4 else 1.0
    growth = (
        exp(w[8])
        * (11.0 - difficulty)
        * (max(stability, MIN_STABILITY) ** -w[9])
        * (exp(w[10] * (1.0 - retr)) - 1.0)
        * hard_penalty
        * easy_bonus
        + 1.0
    )
    return max(MIN_STABILITY, stability * growth)


def next_stability_fail(
    difficulty: float,
    stability: float,
    retr: float,
    w: Tuple[float, ...] = DEFAULT_W,
) -> float:
    failed = (
        w[11]
        * (difficulty ** -w[12])
        * (((stability + 1.0) ** w[13]) - 1.0)
        * exp(w[14] * (1.0 - retr))
    )
    return max(MIN_STABILITY, min(stability, failed))


def interval_days(stability: float, request_retention: float = 0.9) -> int:
    """按目标保持率反推间隔：t = S / FACTOR * (R^(1/DECAY) - 1)。"""
    retention = min(0.97, max(0.7, float(request_retention)))
    days = max(stability, MIN_STABILITY) / FACTOR * (retention ** (1.0 / DECAY) - 1.0)
    return max(1, int(round(days)))


def schedule(
    card: Optional[FsrsCard],
    rating: int,
    now: Optional[datetime] = None,
    today: Optional[date] = None,
    request_retention: float = 0.9,
) -> Tuple[FsrsCard, date, float]:
    """根据本次评分更新卡片，返回（新状态, 下次复习日, 当前可提取性）。

    「忘记」的条目当天仍到期，方便带入同一天的下一轮；其余评分按 FSRS 间隔排到未来。
    """
    rating = min(4, max(1, int(rating)))
    now = now or datetime.utcnow()
    today = today or now.date()
    card = card or FsrsCard()
    elapsed = 0.0
    if card.last_review is not None:
        elapsed = max(0.0, (now - card.last_review).total_seconds() / 86400.0)
    elif card.reps > 0 and card.scheduled_days:
        elapsed = float(card.scheduled_days)

    if card.reps == 0 or card.stability <= 0:
        stability = init_stability(rating)
        difficulty = init_difficulty(rating)
        retr = 1.0
    else:
        retr = retrievability(elapsed, card.stability)
        difficulty = next_difficulty(card.difficulty or init_difficulty(3), rating)
        if rating == 1:
            stability = next_stability_fail(difficulty, card.stability, retr)
        else:
            stability = next_stability_success(difficulty, card.stability, retr, rating)

    lapses = int(card.lapses or 0) + (1 if rating == 1 else 0)
    if rating == 1:
        state = 3 if card.reps else 1
        scheduled = 0  # 当天仍到期
        next_day = today
    else:
        state = 2
        scheduled = interval_days(stability, request_retention)
        next_day = today + timedelta(days=scheduled)

    updated = FsrsCard(
        stability=round(stability, 4),
        difficulty=round(difficulty, 4),
        reps=int(card.reps or 0) + 1,
        lapses=lapses,
        state=state,
        last_review=now,
        scheduled_days=scheduled,
    )
    return updated, next_day, round(retr, 4)


def rating_from_outcome(mode: str, correct: bool, fuzzy: bool = False) -> int:
    """把提示 / 回忆 / 独立作答的对错，映射成 FSRS 评分。"""
    if not correct:
        return 1
    if fuzzy:
        return 2
    mode = (mode or "").strip().lower()
    if mode == "prompt":
        return 2  # 先看了答案再判断，只算「吃力」，避免把对照当掌握
    if mode in {"choice_term", "spell", "independent"}:
        return 3
    return 3


def evidence_weight_for_mode(mode: str) -> float:
    mode = (mode or "").strip().lower()
    return {
        "prompt": 0.35,
        "recall": 0.70,
        "choice_meaning": 0.85,
        "choice_term": 1.00,
        "spell": 1.00,
        "independent": 1.00,
        "quiz": 1.00,
        "flashcard": 0.50,
    }.get(mode, 0.50)


def question_type_for_mode(mode: str) -> str:
    mode = (mode or "").strip().lower()
    if mode in {"spell"}:
        return "blank"
    if mode in {"recall"}:
        return "short"
    return "choice"


def counts_as_daily_complete(mode: str, correct: bool, fuzzy: bool = False) -> bool:
    """只有未对照提示的独立正确作答，才计入当日完成数。"""
    if not correct or fuzzy:
        return False
    mode = (mode or "").strip().lower()
    return mode in {
        "recall",
        "choice_meaning",
        "choice_term",
        "spell",
        "independent",
        "quiz",
    }
