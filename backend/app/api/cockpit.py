from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, get_user_goal
from ..models import User
from ..schemas import CockpitOut, ReadinessOut, RiskOut, TaskOut
from ..services.data_status import attach_status
from ..services.planner import task_to_dict
from ..services.readiness import build_risks, compute_readiness, load_cockpit_rows

router = APIRouter(tags=["学习驾驶舱"])


@router.get("/goals/{goal_id}/cockpit", response_model=CockpitOut)
def cockpit(
    goal_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> CockpitOut:
    goal = get_user_goal(goal_id, user, db)
    today = date.today()
    rows = load_cockpit_rows(user.id, goal.id, today)
    readiness = compute_readiness(db, user, goal, today, rows=rows)
    risks = build_risks(db, user, goal, today, readiness=readiness, rows=rows)

    points = rows["points"]
    point_map = {point.id: point for point in points}
    tasks = sorted(
        (task for task in rows["tasks"] if task.day == today and task.status == "pending"),
        key=lambda task: task.priority,
        reverse=True,
    )
    gaps = rows["gaps"]
    experiments = rows["experiments"]

    payload = {
        "readiness": ReadinessOut(**readiness),
        "risks": [RiskOut(**risk) for risk in risks],
        "critical_tasks": [TaskOut(**task_to_dict(task, point_map)) for task in tasks[:3]],
        "gap_count": len([gap for gap in gaps if gap.status == "candidate"]),
        "verified_gap_count": len([gap for gap in gaps if gap.status == "verified"]),
        "experiment_count": len(experiments),
    }
    attach_status(db, user.id, goal.id, payload, samples=rows["samples"])
    return CockpitOut(**payload)