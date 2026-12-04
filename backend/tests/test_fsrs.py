from datetime import date, datetime, timedelta

from app.services.fsrs import (
    FsrsCard,
    counts_as_daily_complete,
    evidence_weight_for_mode,
    init_difficulty,
    init_stability,
    interval_days,
    rating_from_outcome,
    retrievability,
    schedule,
)


def test_retrievability_is_target_when_elapsed_equals_stability():
    assert abs(retrievability(4.0, 4.0) - 0.9) < 1e-6


def test_init_stability_increases_with_rating():
    assert init_stability(1) < init_stability(2) < init_stability(3) < init_stability(4)


def test_init_difficulty_decreases_with_rating():
    assert init_difficulty(1) > init_difficulty(3) > init_difficulty(4)


def test_first_good_review_schedules_future_day():
    today = date(2026, 12, 3)
    card, next_day, retr = schedule(None, 3, now=datetime(2026, 12, 3, 8, 0, 0), today=today)
    assert card.reps == 1 and card.lapses == 0
    assert card.state == 2
    assert next_day > today
    assert retr == 1.0
    assert card.scheduled_days == interval_days(card.stability)


def test_again_keeps_card_due_today():
    today = date(2026, 12, 3)
    first, _, _ = schedule(None, 3, today=today)
    later, next_day, _ = schedule(
        first, 1, now=datetime(2026, 12, 4, 8, 0, 0), today=date(2026, 12, 4)
    )
    assert later.lapses == 1
    assert later.stability < first.stability
    assert next_day == date(2026, 12, 4)
    assert later.scheduled_days == 0


def test_success_increases_stability_on_review():
    today = date(2026, 12, 3)
    first, next_day, _ = schedule(None, 3, today=today)
    later, later_day, _ = schedule(
        first,
        3,
        now=datetime.combine(next_day, datetime.min.time()) + timedelta(hours=8),
        today=next_day,
    )
    assert later.stability > first.stability
    assert later_day > next_day
    assert later.lapses == 0


def test_prompt_correct_does_not_count_as_daily_complete():
    assert rating_from_outcome("prompt", True) == 2
    assert counts_as_daily_complete("prompt", True) is False
    assert evidence_weight_for_mode("prompt") < evidence_weight_for_mode("recall")


def test_independent_and_recall_correct_count():
    assert counts_as_daily_complete("recall", True) is True
    assert counts_as_daily_complete("spell", True) is True
    assert counts_as_daily_complete("quiz", True) is True
    assert counts_as_daily_complete("recall", False) is False
    assert counts_as_daily_complete("recall", True, fuzzy=True) is False


def test_prompt_weaker_than_independent():
    assert evidence_weight_for_mode("prompt") < evidence_weight_for_mode("spell")
    assert evidence_weight_for_mode("recall") < evidence_weight_for_mode("independent")
