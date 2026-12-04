"""好友申请和好友之间的聊天。双方同意之后才能发消息。"""

from datetime import date, datetime
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..models import Buddy, DirectChat, DirectMessage, FocusSession, FriendRequest, Goal, Task, User


def _pair(left: int, right: int) -> tuple[int, int]:
    return (left, right) if left < right else (right, left)


def _user_brief(row: User) -> dict:
    return {
        "id": row.id,
        "username": row.username,
        "nickname": row.nickname or row.username,
        "school": row.school or "",
    }


def find_user(db: Session, username: str) -> Optional[User]:
    name = (username or "").strip()
    if not name:
        return None
    return db.scalar(select(User).where(User.username == name))


def today_card(db: Session, person: User, today: Optional[date] = None, reveal_task: bool = False) -> dict:
    """好友能看见的只有今天这一件：在不在计时、任务名、分钟。不给掌握度和错题。"""
    today = today or date.today()
    goal = db.scalar(select(Goal).where(Goal.user_id == person.id).order_by(Goal.created_at.desc()).limit(1))
    card = {
        "exam": goal.exam_name if goal else "",
        "state": "idle",
        "task_title": "",
        "minutes": 0,
    }
    if reveal_task:
        card["task_id"] = None
    if goal is None:
        return card

    session = db.scalar(
        select(FocusSession)
        .where(FocusSession.user_id == person.id, FocusSession.status == "active")
        .order_by(FocusSession.started_at.desc())
        .limit(1)
    )
    if session is not None:
        title = ""
        if session.task_id:
            task = db.get(Task, session.task_id)
            title = task.title if task else ""
        card["state"] = "focusing"
        card["task_title"] = title or "计时中"
        card["minutes"] = session.planned_minutes
        if reveal_task:
            card["task_id"] = session.task_id
        return card

    task = db.scalar(
        select(Task)
        .where(
            Task.user_id == person.id,
            Task.goal_id == goal.id,
            Task.day == today,
            Task.status == "pending",
        )
        .order_by(Task.priority.desc(), Task.id.asc())
        .limit(1)
    )
    if task is not None:
        card["state"] = "pending"
        card["task_title"] = task.title
        card["minutes"] = task.duration_min
        if reveal_task:
            card["task_id"] = task.id
        return card

    done = db.scalar(
        select(Task.id).where(
            Task.user_id == person.id,
            Task.goal_id == goal.id,
            Task.day == today,
            Task.status == "done",
        ).limit(1)
    )
    if done is not None:
        card["state"] = "done"
        card["task_title"] = "今天的任务做完了"
    return card


def is_friend(db: Session, user_id: int, other_id: int) -> bool:
    row = db.scalar(select(Buddy).where(Buddy.user_id == user_id, Buddy.buddy_id == other_id))
    return row is not None


def _link_buddies(db: Session, left: int, right: int) -> None:
    for user_id, buddy_id in ((left, right), (right, left)):
        exists = db.scalar(select(Buddy).where(Buddy.user_id == user_id, Buddy.buddy_id == buddy_id))
        if exists is None:
            db.add(Buddy(user_id=user_id, buddy_id=buddy_id))


def ensure_chat(db: Session, left: int, right: int) -> DirectChat:
    low, high = _pair(left, right)
    row = db.scalar(select(DirectChat).where(DirectChat.user_low == low, DirectChat.user_high == high))
    if row is None:
        row = DirectChat(user_low=low, user_high=high, updated_at=datetime.utcnow())
        db.add(row)
        db.flush()
    return row


def _peer_id(chat: DirectChat, user_id: int) -> int:
    return chat.user_high if chat.user_low == user_id else chat.user_low


def _request_out(db: Session, row: FriendRequest, viewer_id: int) -> dict:
    other_id = row.to_user_id if row.from_user_id == viewer_id else row.from_user_id
    other = db.get(User, other_id)
    payload = _user_brief(other) if other else {"id": other_id, "username": "", "nickname": "同学", "school": ""}
    payload.update(
        {
            "request_id": row.id,
            "status": row.status,
            "incoming": row.to_user_id == viewer_id,
            "created_at": row.created_at.isoformat(timespec="seconds"),
        }
    )
    return payload


def send_request(db: Session, user: User, username: str) -> dict:
    other = find_user(db, username)
    if other is None:
        raise ValueError("没有找到这个用户名")
    if other.id == user.id:
        raise ValueError("不能添加自己")
    if is_friend(db, user.id, other.id):
        chat = ensure_chat(db, user.id, other.id)
        db.commit()
        return {"status": "friends", "chat_id": chat.id, "user": _user_brief(other)}

    reverse = db.scalar(
        select(FriendRequest).where(
            FriendRequest.from_user_id == other.id,
            FriendRequest.to_user_id == user.id,
            FriendRequest.status == "pending",
        )
    )
    if reverse is not None:
        return accept_request(db, user, reverse.id)

    existing = db.scalar(
        select(FriendRequest).where(
            FriendRequest.from_user_id == user.id,
            FriendRequest.to_user_id == other.id,
        )
    )
    if existing is None:
        existing = FriendRequest(from_user_id=user.id, to_user_id=other.id, status="pending")
        db.add(existing)
    else:
        existing.status = "pending"
        existing.created_at = datetime.utcnow()
    db.commit()
    db.refresh(existing)
    payload = _request_out(db, existing, user.id)
    payload["status"] = "pending"
    return payload


def accept_request(db: Session, user: User, request_id: int) -> dict:
    row = db.get(FriendRequest, request_id)
    if row is None or row.to_user_id != user.id:
        raise ValueError("没有这条好友申请")
    if row.status != "pending":
        raise ValueError("这条申请已经处理过了")
    row.status = "accepted"
    _link_buddies(db, row.from_user_id, row.to_user_id)
    chat = ensure_chat(db, row.from_user_id, row.to_user_id)
    db.commit()
    other = db.get(User, row.from_user_id)
    return {"status": "friends", "chat_id": chat.id, "user": _user_brief(other) if other else None}


def reject_request(db: Session, user: User, request_id: int) -> dict:
    row = db.get(FriendRequest, request_id)
    if row is None or row.to_user_id != user.id:
        raise ValueError("没有这条好友申请")
    if row.status == "pending":
        row.status = "rejected"
        db.commit()
    return {"status": "rejected", "request_id": row.id}


def inbox(db: Session, user: User) -> dict:
    pending = db.scalars(
        select(FriendRequest)
        .where(
            or_(FriendRequest.from_user_id == user.id, FriendRequest.to_user_id == user.id),
            FriendRequest.status == "pending",
        )
        .order_by(FriendRequest.id.desc())
    ).all()
    incoming = [_request_out(db, row, user.id) for row in pending if row.to_user_id == user.id]
    outgoing = [_request_out(db, row, user.id) for row in pending if row.from_user_id == user.id]

    buddy_rows = db.scalars(select(Buddy).where(Buddy.user_id == user.id)).all()
    chats = []
    for buddy in buddy_rows:
        chat = ensure_chat(db, user.id, buddy.buddy_id)
        peer = db.get(User, buddy.buddy_id)
        if peer is None:
            continue
        last = db.scalar(
            select(DirectMessage)
            .where(DirectMessage.chat_id == chat.id)
            .order_by(DirectMessage.id.desc())
            .limit(1)
        )
        chats.append(
            {
                "id": chat.id,
                "peer_id": peer.id,
                "nickname": peer.nickname or peer.username,
                "username": peer.username,
                "school": peer.school or "",
                "preview": last.text if last else "",
                "updated_at": (last.created_at if last else chat.updated_at).isoformat(timespec="seconds"),
                "study": today_card(db, peer, reveal_task=False),
            }
        )
    db.commit()
    chats.sort(key=lambda item: item["updated_at"], reverse=True)
    return {
        "incoming": incoming,
        "outgoing": outgoing,
        "chats": chats,
        "mine": today_card(db, user, reveal_task=True),
    }


def _own_chat(db: Session, user: User, chat_id: int) -> DirectChat:
    chat = db.get(DirectChat, chat_id)
    if chat is None or user.id not in (chat.user_low, chat.user_high):
        raise ValueError("对话不存在")
    peer = _peer_id(chat, user.id)
    if not is_friend(db, user.id, peer):
        raise ValueError("还不是好友，对方通过后才能聊天")
    return chat


def messages_of(db: Session, user: User, chat_id: int) -> dict:
    chat = _own_chat(db, user, chat_id)
    rows = db.scalars(
        select(DirectMessage).where(DirectMessage.chat_id == chat.id).order_by(DirectMessage.id.asc())
    ).all()
    peer = db.get(User, _peer_id(chat, user.id))
    return {
        "chat_id": chat.id,
        "peer": _user_brief(peer) if peer else None,
        "messages": [
            {
                "id": row.id,
                "sender_id": row.sender_id,
                "mine": row.sender_id == user.id,
                "text": row.text,
                "created_at": row.created_at.isoformat(timespec="seconds"),
            }
            for row in rows
        ],
    }


def send_message(db: Session, user: User, chat_id: int, text: str) -> dict:
    content = (text or "").strip()
    if not content:
        raise ValueError("请先写点什么")
    chat = _own_chat(db, user, chat_id)
    row = DirectMessage(chat_id=chat.id, sender_id=user.id, text=content[:500])
    chat.updated_at = datetime.utcnow()
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "sender_id": row.sender_id,
        "mine": True,
        "text": row.text,
        "created_at": row.created_at.isoformat(timespec="seconds"),
    }
