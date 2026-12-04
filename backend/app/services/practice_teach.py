"""练习中的「讲出来」：用自己的话讲清刚练过的点，教练短追问。

只使用知识点树和本轮题目里已有的名称、释义、易混点。
判断先走规则；若配置了大模型，则在短超时内辅助判断，失败或输出越界一律回退规则。
不编造课程内容、例句或视频，也不替代原有对错计分。
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..llm import llm
from ..models import KnowledgePoint, PracticeSession, PracticeTeachback, User, Goal


VERDICTS = ("pass", "contrast", "probe", "skipped")
MAX_ROUNDS = 2
LLM_TIMEOUT = 6.0
CONTRAST_WORDS = ("不同", "不是", "区别", "而不是", "不像", "差在", "搞混", "相反", "属于", "分开", "对比")
SAME_WORDS = ("就是", "一样", "相同", "没区别", "可以互换", "没有不同")
COACH_WORDS = (
    "为什么", "因为", "所以", "时候", "情况", "前提", "条件", "用", "再", "一句",
    "讲清", "讲清楚", "差别", "不同", "不是", "区别", "对照", "下一题", "还差",
    "自己的话", "易混", "搞混", "适用", "不能", "当成", "先", "再补", "具体",
)

_TERM_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-_]{1,}|[\u4e00-\u9fff]{2,}")
_QUOTE_RE = re.compile(r"「([^」]{1,40})」")


def _today(day: Optional[date] = None) -> date:
    return day or date.today()


def _clean(text: object, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:limit]


def _sibling_name(item: dict, points: Optional[Dict[int, KnowledgePoint]] = None, pool: Optional[List[dict]] = None) -> str:
    kp_id = item.get("kp_id")
    parent = item.get("parent")
    if points and kp_id and kp_id in points:
        point = points[kp_id]
        others = [
            other
            for other in points.values()
            if other.id != point.id and other.parent_id and other.parent_id == point.parent_id
        ]
        if others:
            return others[0].name
        if point.parent_id and point.parent_id in points:
            parent = points[point.parent_id].name
    if pool:
        for other in pool:
            if other.get("kp_id") and other.get("kp_id") != kp_id and other.get("title"):
                if not parent or other.get("parent") == parent:
                    return str(other.get("title"))
    return ""


def _parent_name(item: dict, points: Optional[Dict[int, KnowledgePoint]] = None) -> str:
    if item.get("parent"):
        return str(item.get("parent"))
    kp_id = item.get("kp_id")
    if points and kp_id and kp_id in points:
        point = points[kp_id]
        if point.parent_id and point.parent_id in points:
            return points[point.parent_id].name
    return ""


def build_teach_prompt(
    item: dict,
    points: Optional[Dict[int, KnowledgePoint]] = None,
    pool: Optional[List[dict]] = None,
    *,
    correct: Optional[bool] = None,
) -> Dict:
    title = _clean(item.get("title") or item.get("prompt") or "这一点", 80)
    sibling = _sibling_name(item, points, pool)
    parent = _parent_name(item, points)
    if sibling:
        if correct is False:
            prompt = f"刚才「{title}」还没站住。用自己的话讲一句：它和「{sibling}」差在哪，你刚才可能把哪一点混在一起了？"
        else:
            prompt = f"「{title}」你已经作答了。用自己的话讲一句：为什么是它，它和「{sibling}」有什么不同？"
        hint = "不必背定义，把差别说清楚就行。"
    else:
        if correct is False:
            prompt = f"刚才「{title}」还没站住。用自己的话讲一句：它在什么情况下用，什么时候会用错？"
        else:
            prompt = f"「{title}」你已经作答了。用自己的话讲一句：它在什么情况下用，别和什么搞混？"
        hint = "讲清适用条件，比复述名词更有用。"
    return {
        "needed": True,
        "item_key": item.get("item_key"),
        "kp_id": item.get("kp_id"),
        "title": title,
        "prompt": prompt,
        "hint": hint,
        "sibling": sibling,
        "parent": parent,
        "round": 1,
        "max_rounds": MAX_ROUNDS,
    }


def should_open_teachback(session: PracticeSession, item: dict, mode: str) -> bool:
    if (session.filter_key or "") != "today":
        return False
    if item.get("kind") == "apply" or str(item.get("item_key") or "").endswith(":apply"):
        return False
    if (mode or session.mode) == "prompt":
        return False
    if not (item.get("title") or item.get("prompt")):
        return False
    return True


def _facts_from_item(item: dict, points=None, pool=None) -> Dict[str, str]:
    title = _clean(item.get("title") or item.get("prompt") or "", 80)
    return {
        "title": title,
        "answer": _clean(item.get("answer") or item.get("spell_answer") or "", 200),
        "parent": _parent_name(item, points),
        "sibling": _sibling_name(item, points, pool),
    }


def _has_any(text: str, needles: Tuple[str, ...]) -> bool:
    return any(word and word in text for word in needles)


def _mentions(text: str, term: str) -> bool:
    term = (term or "").strip()
    if not term:
        return False
    if term.lower() in text.lower():
        return True
    # 术语被拆开写时，用长度>=2的片段再扫一次
    parts = [term] + re.findall(r"[A-Za-z][A-Za-z0-9\-_]{1,}|[\u4e00-\u9fff]{2,}", term)
    return any(part.lower() in text.lower() for part in parts if len(part) >= 2)


def rule_judge(speech: str, facts: Dict[str, str], *, round_no: int = 1) -> Dict:
    text = _clean(speech, 400)
    title = facts.get("title") or ""
    answer = facts.get("answer") or ""
    sibling = facts.get("sibling") or ""
    parent = facts.get("parent") or ""
    round_no = int(round_no or 1)

    compact = re.sub(r"\s+", "", text)
    if title and compact in {re.sub(r"\s+", "", title), re.sub(r"\s+", "", answer)}:
        return {
            "verdict": "probe" if round_no < MAX_ROUNDS else "contrast",
            "reason": "这还只是在重复名称，没有讲出为什么。",
            "followup": f"换一种说法：什么时候该用「{title}」" + (f"，而不能当成「{sibling}」？" if sibling else "，用错了会怎样？"),
            "engine": "rule",
        }
    if len(text) < 8:
        return {
            "verdict": "probe" if round_no < MAX_ROUNDS else "contrast",
            "reason": "这句太短了，再用自己的话多讲半句。",
            "followup": f"再具体一点：为什么是「{title}」，它不能当成什么来用？" if title else "再用自己的话多讲半句，把用法说清楚。",
            "engine": "rule",
        }

    has_title = _mentions(text, title)
    has_answer = _mentions(text, answer)
    has_sibling = _mentions(text, sibling)
    has_parent = _mentions(text, parent)
    has_contrast = _has_any(text, CONTRAST_WORDS)
    confused = bool(sibling and has_sibling and _has_any(text, SAME_WORDS))

    if confused:
        return {
            "verdict": "contrast",
            "reason": f"「{title}」和「{sibling}」不是一回事。下一题会把这两个点放到对照里。",
            "followup": "",
            "engine": "rule",
        }

    passed = False
    if sibling:
        passed = (has_title or has_answer or has_parent) and (has_sibling or has_contrast) and len(text) >= 16
    else:
        passed = (has_title or has_answer) and (has_contrast or len(text) >= 20)

    if passed:
        reason = "这句把差别讲清楚了。" if sibling else "这句把用法讲清楚了。"
        return {"verdict": "pass", "reason": reason, "followup": "", "engine": "rule"}

    if round_no < MAX_ROUNDS:
        if sibling:
            followup = f"再补一句：它和「{sibling}」到底差在哪？什么时候不能当成「{sibling}」用？"
            reason = "主干有了，还差和易混点的对照。"
        else:
            followup = f"再换一种问法：什么时候该用「{title}」，用错了会怎样？"
            reason = "再把适用条件讲具体一点。"
        return {"verdict": "probe", "reason": reason, "followup": followup, "engine": "rule"}

    if sibling:
        reason = f"还没把「{title}」和「{sibling}」分开。下一题会对着这两个点对照。"
    else:
        reason = f"「{title}」还没讲到点上。下一题换一种问法再练一次。"
    return {"verdict": "contrast", "reason": reason, "followup": "", "engine": "rule"}


def _allowed_blob(facts: Dict[str, str], speech: str, prompt: str = "") -> str:
    bits = [facts.get("title") or "", facts.get("answer") or "", facts.get("parent") or "", facts.get("sibling") or "", speech, prompt]
    bits.extend(COACH_WORDS)
    return "".join(bits)


def _llm_text_ok(text: str, allowed: str) -> bool:
    if not text:
        return True
    blob = allowed
    blob_lower = blob.lower()
    for quoted in _QUOTE_RE.findall(text):
        if quoted and quoted not in blob and quoted.lower() not in blob_lower:
            return False
    for term in _TERM_RE.findall(text):
        if term.isascii():
            if len(term) >= 3 and term.lower() not in blob_lower:
                return False
        elif len(term) >= 2 and term not in blob:
            return False
    return True


def _sanitize_llm(data: object, facts: Dict[str, str], speech: str, prompt: str) -> Optional[Dict]:
    if not isinstance(data, dict):
        return None
    verdict = str(data.get("verdict") or "").strip().lower()
    if verdict not in ("pass", "contrast", "probe"):
        return None
    reason = _clean(data.get("reason") or "", 80)
    followup = _clean(data.get("followup") or "", 80)
    if verdict != "probe":
        followup = ""
    if verdict == "probe" and not followup:
        return None
    allowed = _allowed_blob(facts, speech, prompt)
    if not _llm_text_ok(reason, allowed) or not _llm_text_ok(followup, allowed):
        return None
    if not reason:
        return None
    return {"verdict": verdict, "reason": reason, "followup": followup, "engine": "llm"}


async def _llm_judge(speech: str, facts: Dict[str, str], *, prompt: str, round_no: int, correct: Optional[bool]) -> Optional[Dict]:
    if not llm.available:
        return None
    material = {
        "名称": facts.get("title") or "",
        "所属": facts.get("parent") or "",
        "易混点": facts.get("sibling") or "",
        "参考要点": facts.get("answer") or "",
        "刚才作答": "对" if correct else ("错" if correct is False else "已作答"),
        "第几轮": round_no,
        "学生讲解": speech[:400],
    }
    system = (
        "你是学迹教练，只判断学生是否用自己的话讲清了给定材料里的知识点，以及是否把它和易混点分开。"
        "只能使用「已知材料」里出现的名称和说法。"
        "禁止编造材料中没有的概念、例句、数字、步骤或视频。"
        '只输出 JSON：{"verdict":"pass|contrast|probe","reason":"不超过40字","followup":"仅当 verdict 为 probe 时，用材料里的名称再追问一句，否则空字符串"}。'
        "pass：已经用自己的话讲清原因或差别；contrast：把易混点讲成一回事，或完全没分开；probe：还差一句，需要换一种问法追问。"
    )
    user = "已知材料：" + json.dumps(material, ensure_ascii=False)
    try:
        data = await asyncio.wait_for(
            llm.chat_json(system, user, max_tokens=220, timeout=LLM_TIMEOUT, prompt_id="practice.teach"),
            timeout=LLM_TIMEOUT + 1,
        )
    except Exception:
        return None
    return _sanitize_llm(data, facts, speech, prompt)


def _public_prompt(row: PracticeTeachback, item_prompt: Optional[dict] = None) -> Dict:
    payload = item_prompt or {}
    return {
        "needed": True,
        "item_key": row.item_key,
        "kp_id": row.kp_id,
        "title": row.title,
        "prompt": row.followup_prompt or row.prompt,
        "hint": payload.get("hint") or "用自己的话讲，不必写成定义。",
        "sibling": payload.get("sibling") or "",
        "parent": payload.get("parent") or "",
        "round": int(row.round or 1),
        "max_rounds": MAX_ROUNDS,
        "verdict": row.verdict,
        "reason": row.reason or "",
    }


def open_teachback(
    db: Session,
    user: User,
    goal: Goal,
    session: PracticeSession,
    item: dict,
    *,
    mode: str,
    correct: Optional[bool],
    points=None,
    pool=None,
    today: Optional[date] = None,
) -> Optional[Dict]:
    if not should_open_teachback(session, item, mode):
        return None
    today = _today(today)
    item_key = str(item.get("item_key") or "")
    existing = db.scalar(
        select(PracticeTeachback).where(
            PracticeTeachback.user_id == user.id,
            PracticeTeachback.goal_id == goal.id,
            PracticeTeachback.session_id == session.id,
            PracticeTeachback.item_key == item_key,
        )
    )
    if existing and existing.verdict in {"pass", "contrast", "skipped"}:
        return None
    prompt = build_teach_prompt(item, points, pool, correct=correct)
    facts = _facts_from_item(item, points, pool)
    if existing is None:
        existing = PracticeTeachback(
            user_id=user.id,
            goal_id=goal.id,
            session_id=session.id,
            item_key=item_key,
            kp_id=item.get("kp_id"),
            day=today,
            title=prompt["title"],
            prompt=prompt["prompt"],
            facts_json=json.dumps(facts, ensure_ascii=False),
            verdict="pending",
            round=1,
        )
        db.add(existing)
        db.flush()
    return _public_prompt(existing, prompt)


async def submit_teachback(
    db: Session,
    user: User,
    goal: Goal,
    session_id: int,
    item_key: str,
    speech: str,
    *,
    skip: bool = False,
    today: Optional[date] = None,
) -> Dict:
    session = db.get(PracticeSession, session_id)
    if session is None or session.user_id != user.id or session.goal_id != goal.id:
        raise ValueError("没有这一轮练习")
    if (session.filter_key or "") != "today":
        raise ValueError("只有按今天学过的练才会追问讲解")
    row = db.scalar(
        select(PracticeTeachback).where(
            PracticeTeachback.user_id == user.id,
            PracticeTeachback.goal_id == goal.id,
            PracticeTeachback.session_id == session_id,
            PracticeTeachback.item_key == item_key,
        )
    )
    if row is None:
        raise ValueError("这一题还没有进入讲解")
    if row.verdict in {"pass", "contrast", "skipped"}:
        raise ValueError("这一点已经讲过了")

    items = json.loads(session.items_json or "[]")
    item = next((row_item for row_item in items if row_item.get("item_key") == item_key), {}) or {}
    facts = json.loads(row.facts_json or "{}") if row.facts_json else _facts_from_item(item)
    results = json.loads(session.results_json or "[]")
    recap = next((row_item for row_item in results if row_item.get("item_key") == item_key), {}) or {}
    correct = recap.get("correct")
    round_no = int(row.round or 1)

    if skip:
        row.verdict = "skipped"
        row.reason = "这一点先记下，稍后还可以再讲。"
        row.engine = "rule"
        row.updated_at = datetime.utcnow()
        db.commit()
        return {
            "item_key": item_key,
            "verdict": "skipped",
            "reason": row.reason,
            "followup": "",
            "engine": "rule",
            "done": True,
            "teachback": None,
            "daily": teachback_progress(db, user.id, goal.id, today),
        }

    text = _clean(speech, 400)
    if not text:
        raise ValueError("先用自己的话讲一句再继续")

    ruled = rule_judge(text, facts, round_no=round_no)
    judged = await _llm_judge(text, facts, prompt=row.followup_prompt or row.prompt, round_no=round_no, correct=correct)
    result = judged or ruled

    if round_no >= MAX_ROUNDS and result["verdict"] == "probe":
        # 第二轮不再无限追问，收束到对照或过关
        fallback = rule_judge(text, facts, round_no=MAX_ROUNDS)
        if fallback["verdict"] == "probe":
            fallback = {**fallback, "verdict": "contrast", "followup": ""}
        result = judged if judged and judged["verdict"] != "probe" else fallback
        if result["verdict"] == "probe":
            result = {**ruled, "verdict": "contrast", "followup": "", "engine": ruled["engine"]}

    if round_no == 1:
        row.speech = text
    else:
        row.followup_speech = text
    row.engine = result["engine"]
    row.reason = result["reason"]
    row.updated_at = datetime.utcnow()

    if result["verdict"] == "probe":
        row.verdict = "probe"
        row.followup_prompt = result["followup"]
        row.round = min(MAX_ROUNDS, round_no + 1)
        db.commit()
        prompt = {
            "hint": "换一种说法再讲一句就好。",
            "sibling": facts.get("sibling") or "",
            "parent": facts.get("parent") or "",
        }
        payload = _public_prompt(row, prompt)
        payload["reason"] = result["reason"]
        return {
            "item_key": item_key,
            "verdict": "probe",
            "reason": result["reason"],
            "followup": result["followup"],
            "engine": result["engine"],
            "done": False,
            "teachback": payload,
            "daily": teachback_progress(db, user.id, goal.id, today),
        }

    row.verdict = result["verdict"]
    row.round = round_no
    db.commit()
    return {
        "item_key": item_key,
        "verdict": result["verdict"],
        "reason": result["reason"],
        "followup": "",
        "engine": result["engine"],
        "done": True,
        "teachback": None,
        "daily": teachback_progress(db, user.id, goal.id, today),
    }


def teachback_progress(db: Session, user_id: int, goal_id: int, today: Optional[date] = None) -> Dict:
    today = _today(today)
    rows = db.scalars(
        select(PracticeTeachback).where(
            PracticeTeachback.user_id == user_id,
            PracticeTeachback.goal_id == goal_id,
            PracticeTeachback.day == today,
        )
    ).all()
    passed = [row for row in rows if row.verdict == "pass"]
    pending = [row for row in rows if row.verdict in {"pending", "probe"}]
    skipped = [row for row in rows if row.verdict == "skipped"]
    contrast = [row for row in rows if row.verdict == "contrast"]
    latest = None
    if rows:
        latest = max(rows, key=lambda row: row.updated_at or row.created_at)
    line = ""
    if latest and latest.verdict == "pass":
        line = f"刚才把「{latest.title}」讲清楚了。"
    elif latest and latest.verdict == "contrast":
        line = latest.reason or f"「{latest.title}」还要和易混点对照一下。"
    elif latest and latest.verdict == "probe":
        line = f"「{latest.title}」还差一句，练习里正在追问。"
    elif pending:
        line = f"还有 {len(pending)} 个刚练过的点，等你用自己的话讲出来。"
    elif passed:
        line = f"今天已经讲清 {len(passed)} 个点。"
    elif not rows:
        line = "练完后用自己的话讲出来，这才算真正会了。"
    return {
        "teachback_passed": len(passed),
        "teachback_pending": len(pending),
        "teachback_contrast": len(contrast),
        "teachback_skipped": len(skipped),
        "teachback_line": line,
    }


def attach_teachback(progress: dict, stats: Optional[dict] = None) -> dict:
    payload = dict(progress or {})
    stats = stats or {}
    payload["teachback_passed"] = int(stats.get("teachback_passed") or 0)
    payload["teachback_pending"] = int(stats.get("teachback_pending") or 0)
    payload["teachback_contrast"] = int(stats.get("teachback_contrast") or 0)
    payload["teachback_skipped"] = int(stats.get("teachback_skipped") or 0)
    payload["teachback_line"] = stats.get("teachback_line") or payload.get("teachback_line") or ""
    return payload
