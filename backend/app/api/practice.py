"""练习闭环接口：分轮练习、收藏、自定义导入。"""

from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..cache import cache
from ..database import get_db
from ..deps import get_current_user, get_user_goal
from ..models import User
from ..services import practice as practice_service

router = APIRouter(tags=["练习闭环"])


class PracticeStartIn(BaseModel):
    round_size: int = Field(default=10)
    mode: str = Field(default="recall", max_length=32)
    filter: str = Field(default="due", max_length=16)
    item_types: Optional[List[str]] = None
    kp_id: Optional[int] = None


class PracticeAnswerIn(BaseModel):
    item_key: str = Field(min_length=1, max_length=80)
    remembered: Optional[bool] = None
    chosen_key: Optional[str] = Field(default=None, max_length=8)
    typed: Optional[str] = Field(default=None, max_length=128)
    fuzzy: bool = False


class PracticeStarIn(BaseModel):
    item_type: str = Field(max_length=16)
    ref: str = Field(min_length=1, max_length=64)
    starred: bool = True
    kp_id: Optional[int] = None


@router.get("/goals/{goal_id}/practice/status")
def practice_status(
    goal_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    goal = get_user_goal(goal_id, user, db)
    return practice_service.status(db, user, goal)


@router.post("/goals/{goal_id}/practice/start")
def practice_start(
    goal_id: int,
    payload: PracticeStartIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    goal = get_user_goal(goal_id, user, db)
    try:
        return practice_service.start_session(
            db,
            user,
            goal,
            round_size=payload.round_size,
            mode=payload.mode,
            filter_key=payload.filter,
            item_types=payload.item_types,
            kp_id=payload.kp_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/goals/{goal_id}/practice/sessions/{session_id}/answer")
def practice_answer(
    goal_id: int,
    session_id: int,
    payload: PracticeAnswerIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    goal = get_user_goal(goal_id, user, db)
    try:
        result = practice_service.answer_session_item(
            db,
            user,
            goal,
            session_id,
            payload.item_key,
            remembered=payload.remembered,
            chosen_key=payload.chosen_key,
            typed=payload.typed,
            fuzzy=payload.fuzzy,
        )
    except ValueError as exc:
        message = str(exc)
        status = 404 if "不存在" in message or "没有这个" in message else 400
        raise HTTPException(status_code=status, detail=message) from exc
    cache.invalidate_dashboard(user.id, goal.id)
    return result


class PracticeTeachIn(BaseModel):
    item_key: str = Field(min_length=1, max_length=80)
    speech: str = Field(default="", max_length=400)
    skip: bool = False


@router.post("/goals/{goal_id}/practice/sessions/{session_id}/teach")
async def practice_teach(
    goal_id: int,
    session_id: int,
    payload: PracticeTeachIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    goal = get_user_goal(goal_id, user, db)
    try:
        from ..services.practice_teach import submit_teachback

        result = await submit_teachback(
            db,
            user,
            goal,
            session_id,
            payload.item_key,
            payload.speech,
            skip=payload.skip,
        )
    except ValueError as exc:
        message = str(exc)
        status = 404 if "没有" in message or "不存在" in message else 400
        raise HTTPException(status_code=status, detail=message) from exc
    cache.invalidate_dashboard(user.id, goal.id)
    return result


@router.post("/goals/{goal_id}/practice/sessions/{session_id}/finish")
def practice_finish(
    goal_id: int,
    session_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    goal = get_user_goal(goal_id, user, db)
    try:
        result = practice_service.finish_session(db, user, goal, session_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    cache.invalidate_dashboard(user.id, goal.id)
    return result


@router.post("/goals/{goal_id}/practice/star")
def practice_star(
    goal_id: int,
    payload: PracticeStarIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    goal = get_user_goal(goal_id, user, db)
    try:
        result = practice_service.set_star(
            db, user, goal, payload.item_type, payload.ref, payload.starred, payload.kp_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    cache.invalidate_dashboard(user.id, goal.id)
    return result


@router.get("/goals/{goal_id}/practice/custom")
def practice_custom_list(
    goal_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    goal = get_user_goal(goal_id, user, db)
    return practice_service.list_custom_entries(db, user, goal, limit=limit)


@router.post("/goals/{goal_id}/practice/import")
async def practice_import(
    goal_id: int,
    file: UploadFile = File(...),
    source_name: str = Form(default=""),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    goal = get_user_goal(goal_id, user, db)
    raw = await file.read()
    try:
        result = practice_service.import_entries(
            db, user, goal, file.filename or "import.txt", raw, source_name=source_name
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    cache.invalidate_dashboard(user.id, goal.id)
    return result
