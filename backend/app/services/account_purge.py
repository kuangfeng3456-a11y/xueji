"""注销账号时清掉该用户名下的学习数据与登录凭据。"""

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..models import (
    AcademicLink,
    AcademicSyncLog,
    Base,
    Buddy,
    ClassAssignment,
    ClassMember,
    CoachMessage,
    CoachSession,
    ExamPrepDay,
    ExperimentMetric,
    Goal,
    KnowledgeDependency,
    KnowledgeEdge,
    KnowledgePoint,
    SchoolClass,
    SkillPackage,
    Task,
    TaskVariant,
    User,
)


def _ids(db: Session, model, column, value: int) -> list:
    return [row[0] for row in db.query(model.id).filter(column == value).all()]


def purge_goal(db: Session, goal_id: int) -> None:
    """删掉一个目标及其名下的学习数据。

    MySQL 会拒绝先删被外键引用的父行。这里在 MySQL 上暂时关掉检查，
    按 goal_id / kp_id 清完再删目标本身。
    """
    dialect = db.get_bind().dialect.name
    if dialect == "mysql":
        db.execute(text("SET FOREIGN_KEY_CHECKS=0"))
    try:
        task_ids = _ids(db, Task, Task.goal_id, goal_id)
        if task_ids:
            db.query(TaskVariant).filter(TaskVariant.task_id.in_(task_ids)).delete(
                synchronize_session=False
            )
        point_ids = _ids(db, KnowledgePoint, KnowledgePoint.goal_id, goal_id)
        if point_ids:
            for mapper in Base.registry.mappers:
                model = mapper.class_
                if "kp_id" not in mapper.columns or "goal_id" in mapper.columns:
                    continue
                db.query(model).filter(model.kp_id.in_(point_ids)).delete(
                    synchronize_session=False
                )
        for mapper in Base.registry.mappers:
            model = mapper.class_
            if model is Goal or "goal_id" not in mapper.columns:
                continue
            db.query(model).filter(model.goal_id == goal_id).delete(synchronize_session=False)
        db.query(KnowledgePoint).filter(KnowledgePoint.goal_id == goal_id).delete(
            synchronize_session=False
        )
        goal = db.get(Goal, goal_id)
        if goal is not None:
            db.delete(goal)
    finally:
        if dialect == "mysql":
            db.execute(text("SET FOREIGN_KEY_CHECKS=1"))


def purge_user(db: Session, user_id: int) -> None:
    dialect = db.get_bind().dialect.name
    if dialect == "mysql":
        # 表之间有外键，而下面按模型登记顺序删除。MySQL 会拒绝先删父表，
        # SQLite 默认不强制外键，所以只在 MySQL 上暂时关掉检查。
        db.execute(text("SET FOREIGN_KEY_CHECKS=0"))
    try:
        _purge_user_rows(db, user_id)
    finally:
        if dialect == "mysql":
            db.execute(text("SET FOREIGN_KEY_CHECKS=1"))


def _purge_user_rows(db: Session, user_id: int) -> None:
    goal_ids = _ids(db, Goal, Goal.user_id, user_id)
    session_ids = _ids(db, CoachSession, CoachSession.user_id, user_id)
    if session_ids:
        db.query(CoachMessage).filter(CoachMessage.session_id.in_(session_ids)).delete(
            synchronize_session=False
        )

    link_ids = _ids(db, AcademicLink, AcademicLink.owner_id, user_id)
    if link_ids:
        db.query(AcademicSyncLog).filter(AcademicSyncLog.link_id.in_(link_ids)).delete(
            synchronize_session=False
        )
        db.query(AcademicLink).filter(AcademicLink.id.in_(link_ids)).delete(
            synchronize_session=False
        )

    class_ids = _ids(db, SchoolClass, SchoolClass.owner_id, user_id)
    if class_ids:
        db.query(ClassAssignment).filter(ClassAssignment.class_id.in_(class_ids)).delete(
            synchronize_session=False
        )
        db.query(ClassMember).filter(ClassMember.class_id.in_(class_ids)).delete(
            synchronize_session=False
        )
    db.query(ClassAssignment).filter(ClassAssignment.created_by == user_id).delete(
        synchronize_session=False
    )
    db.query(Buddy).filter((Buddy.user_id == user_id) | (Buddy.buddy_id == user_id)).delete(
        synchronize_session=False
    )

    task_ids = _ids(db, Task, Task.user_id, user_id)
    if task_ids:
        db.query(TaskVariant).filter(TaskVariant.task_id.in_(task_ids)).delete(
            synchronize_session=False
        )
    db.query(ExperimentMetric).filter(ExperimentMetric.user_id == user_id).delete(
        synchronize_session=False
    )
    db.query(ExamPrepDay).filter(ExamPrepDay.user_id == user_id).delete(synchronize_session=False)

    db.query(SkillPackage).filter(SkillPackage.author_id == user_id).update(
        {SkillPackage.author_id: None}, synchronize_session=False
    )
    db.query(SkillPackage).filter(SkillPackage.reviewer_id == user_id).update(
        {SkillPackage.reviewer_id: None}, synchronize_session=False
    )

    skip = {User, Goal}
    for mapper in Base.registry.mappers:
        model = mapper.class_
        if model in skip or "user_id" not in mapper.columns:
            continue
        db.query(model).filter(model.user_id == user_id).delete(synchronize_session=False)

    if goal_ids:
        db.query(KnowledgeDependency).filter(KnowledgeDependency.goal_id.in_(goal_ids)).delete(
            synchronize_session=False
        )
        db.query(KnowledgeEdge).filter(KnowledgeEdge.goal_id.in_(goal_ids)).delete(
            synchronize_session=False
        )
        keep = {User, Goal, KnowledgePoint, KnowledgeDependency, KnowledgeEdge}
        for mapper in Base.registry.mappers:
            model = mapper.class_
            if model in keep or "goal_id" not in mapper.columns:
                continue
            db.query(model).filter(model.goal_id.in_(goal_ids)).delete(synchronize_session=False)
        db.query(KnowledgePoint).filter(KnowledgePoint.goal_id.in_(goal_ids)).delete(
            synchronize_session=False
        )
        db.query(Goal).filter(Goal.id.in_(goal_ids)).delete(synchronize_session=False)

    if class_ids:
        db.query(SchoolClass).filter(SchoolClass.id.in_(class_ids)).delete(
            synchronize_session=False
        )

    user = db.get(User, user_id)
    if user is not None:
        db.delete(user)
