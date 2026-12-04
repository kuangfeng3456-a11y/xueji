from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, get_user_goal
from ..models import User
from ..schemas import (
    CognitiveLoadApplyIn,
    CognitiveLoadOut,
    EvidenceOut,
)
from ..services.cognitive_load import apply_load, compute_load
from ..services.data_status import attach_status
from ..services.evidence import list_evidence

router = APIRouter(tags=["证据链与认知负荷"])


@router.get("/goals/{goal_id}/evidence", response_model=List[EvidenceOut])
def evidence_chain(
    goal_id: int,
    kind: Optional[str] = Query(default=None),
    limit: int = Query(default=40, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> List[EvidenceOut]:
    goal = get_user_goal(goal_id, user, db)
    return [EvidenceOut(**item) for item in list_evidence(db, user, goal.id, kind, limit)]


@router.get("/goals/{goal_id}/cognitive-load", response_model=CognitiveLoadOut)
def cognitive_load(
    goal_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> CognitiveLoadOut:
    from datetime import date

    from ..services.readiness import load_cockpit_rows

    goal = get_user_goal(goal_id, user, db)
    rows = load_cockpit_rows(user.id, goal.id, date.today())
    data = attach_status(
        db, user.id, goal.id, compute_load(db, user, goal, rows=rows), samples=rows["samples"]
    )
    return CognitiveLoadOut(**data)


@router.post("/goals/{goal_id}/cognitive-load/apply")
def apply_cognitive_load(
    goal_id: int,
    payload: CognitiveLoadApplyIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    goal = get_user_goal(goal_id, user, db)
    return apply_load(db, user, goal, payload.action)