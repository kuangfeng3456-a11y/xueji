"""把演示账号里「大学英语四级」目标的考试日校正为近期 CET-4 笔试日。"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import or_, select

from app.database import SessionLocal
from app.models import Goal


def next_cet4(today: date | None = None) -> date:
    today = today or date.today()
    candidates = [date(2026, 12, 12), date(2027, 6, 12), date(2027, 12, 11)]
    return next((day for day in candidates if day >= today), today + timedelta(days=45))


def main() -> None:
    target = next_cet4()
    updated = 0
    with SessionLocal() as db:
        goals = db.scalars(
            select(Goal).where(
                or_(
                    Goal.exam_name.contains("四级"),
                    Goal.exam_name.contains("CET-4"),
                    Goal.exam_name.contains("CET4"),
                )
            )
        ).all()
        for goal in goals:
            if goal.exam_date != target:
                goal.exam_date = target
                updated += 1
        db.commit()
    print(f"cet4_exam_date={target.isoformat()} updated={updated}")


if __name__ == "__main__":
    main()
