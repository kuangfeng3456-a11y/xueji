"""语音问答：规则优先的教练问答，可选大模型润色。"""

from datetime import date, datetime, timedelta
from typing import Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..llm import llm
from ..models import Goal, KnowledgePoint, Mastery, Mistake, Task, User
from .rules import days_left
from .validator import scan_text


def _accept_model_text(text: Optional[str], fallback: str) -> Tuple[str, str]:
    cleaned = (text or "").strip()
    if cleaned and not scan_text(cleaned):
        return cleaned, "llm"
    return fallback, "rule"


def _today_tasks(db: Session, user_id: int, goal_id: int, today: date):
    return db.scalars(
        select(Task).where(
            Task.user_id == user_id,
            Task.goal_id == goal_id,
            Task.day == today,
            Task.status != "skipped",
        ).order_by(Task.priority.desc())
    ).all()


def _mastery_items(db: Session, user_id: int, goal_id: int):
    points = db.scalars(select(KnowledgePoint).where(KnowledgePoint.goal_id == goal_id)).all()
    rows = (
        db.scalars(
            select(Mastery).where(
                Mastery.user_id == user_id,
                Mastery.kp_id.in_([point.id for point in points] or [0]),
            )
        ).all()
        if points
        else []
    )
    point_map = {point.id: point.name for point in points}
    items = [
        {"name": point_map.get(row.kp_id, ""), "value": row.value}
        for row in rows
        if point_map.get(row.kp_id)
    ]
    items.sort(key=lambda item: item["value"])
    return items


def _actions(*items: dict) -> list:
    return [item for item in items if item and item.get("path")]


def _point_id(db: Session, goal_id: int, name: str) -> Optional[int]:
    row = db.scalars(
        select(KnowledgePoint).where(
            KnowledgePoint.goal_id == goal_id,
            KnowledgePoint.name == name,
        )
    ).first()
    return row.id if row else None


def build_rule_answer(
    db: Session, user: User, goal: Optional[Goal], question: str, today: Optional[date] = None
) -> Tuple[str, list, list]:
    """返回 (回答, 追问建议, 可跳转动作)。

    动作借鉴 StudyLoop / Tilearn：教练不只给建议，还把学生直接送进练习。
    """
    today = today or date.today()
    question = (question or "").strip()
    if not goal:
        return (
            "你还没有设置考试目标。先到「目标与资料」填写考试名称、考试日期和每天可用时间，"
            "我才能给出针对性的学习建议。",
            ["创建考试目标", "导入学习资料"],
            _actions({"label": "去设置目标", "path": "/setup"}),
        )

    remain = days_left(goal.exam_date, today)
    tasks = _today_tasks(db, user.id, goal.id, today)
    pending = [task for task in tasks if task.status == "pending"]
    mastery_items = _mastery_items(db, user.id, goal.id)
    weakest = mastery_items[:3]
    since = datetime.combine(today - timedelta(days=7), datetime.min.time())
    mistakes = db.scalars(
        select(Mistake).where(
            Mistake.user_id == user.id,
            Mistake.goal_id == goal.id,
            Mistake.created_at >= since,
        )
    ).all()

    def has(*words: str) -> bool:
        return any(word in question for word in words)

    weak_name = weakest[0]["name"] if weakest else ""
    weak_id = _point_id(db, goal.id, weak_name) if weak_name else None

    if has("几天", "倒计时", "还有多久", "什么时候考"):
        return (
            f"距离「{goal.exam_name}」还有 {remain} 天，每天可用 {goal.daily_minutes} 分钟。"
            f"按当前节奏，建议优先完成带「复习」标签的任务。",
            ["今天学什么", "我的薄弱点"],
            _actions({"label": "打开今日任务", "path": "/today"}),
        )

    if has("写作", "作文", "议论文", "写一段"):
        writing_id = _point_id(db, goal.id, "写作") or weak_id
        return (
            "写作要练「产出」，不是再看知识点说明。"
            "先写 1 段带论点的英文（约 120 词），再补 1 道议论文结构提纲；写完立刻对照批改。"
            "你卡在开头、论据还是收束？回我一个，我下一条只盯那一块。",
            ["卡在开头", "论据写不出来", "不会收束", "考我议论文结构"],
            _actions(
                {
                    "label": "立刻写作练习",
                    "path": "/today",
                    "query": {"tab": "quiz", "kp": writing_id or "", "count": 2},
                },
                {"label": "去专注写 20 分钟", "path": "/today", "query": {"tab": "focus"}},
            ),
        )

    if has("考我", "测我", "出题", "小测", "quiz"):
        target = weak_name or "当前薄弱点"
        target_id = weak_id
        for item in mastery_items:
            if item["name"] and item["name"] in question:
                target = item["name"]
                target_id = _point_id(db, goal.id, target)
                break
        return (
            f"好，直接测「{target}」。我会按这个考点出题；做完回来告诉我错在哪，再决定要不要苏格拉底追问。",
            [f"为什么错在{target}", "换个薄弱点考我", "今天学什么"],
            _actions(
                {
                    "label": f"开始测「{target}」",
                    "path": "/today",
                    "query": {"tab": "quiz", "kp": target_id or "", "count": 3},
                }
            ),
        )

    if has("怎么练", "下一步", "该怎么", "不稳", "不会", "练什么"):
        target = weak_name or "薄弱点"
        for item in mastery_items:
            if item["name"] and item["name"] in question:
                target = item["name"]
                break
        target_id = _point_id(db, goal.id, target)
        if "写作" in target or has("写作"):
            return build_rule_answer(db, user, goal, "写作怎么练", today)
        return (
            f"「{target}」还不稳时，不要先看长文讲解。"
            f"先做 3 道对应随堂测定位错因，再用 1 张闪卡把概念压住，最后跟读或复述一句相关表达。"
            f"你更想先测题，还是先跟读？",
            ["先测 3 题", "先跟读一句", "为什么先测再讲"],
            _actions(
                {
                    "label": f"测「{target}」3 题",
                    "path": "/today",
                    "query": {"tab": "quiz", "kp": target_id or "", "count": 3},
                },
                {"label": "打开跟读评测", "path": "/today", "query": {"tab": "voice", "mode": "shadow"}},
                {"label": "闪卡复习", "path": "/today", "query": {"tab": "flash"}},
            ),
        )

    if has("薄弱", "弱项", "哪里差", "最差", "短板"):
        if not weakest:
            return (
                "还没有掌握度数据。先导入知识点并完成几次自测，我就能找出你的薄弱点。",
                ["导入资料"],
                _actions({"label": "去导入资料", "path": "/setup"}),
            )
        names = "、".join(f"{item['name']}（{item['value'] * 100:.0f}%）" for item in weakest)
        return (
            f"当前最薄弱的是：{names}。"
            f"先对「{weak_name}」做 3 道随堂测，错因出来后再决定讲概念还是练方法。",
            [f"考我{weak_name}", f"{weak_name}怎么练", "今天学什么"],
            _actions(
                {
                    "label": f"立刻测「{weak_name}」",
                    "path": "/today",
                    "query": {"tab": "quiz", "kp": weak_id or "", "count": 3},
                }
            ),
        )

    if has("今天", "学什么", "干什么", "任务", "安排"):
        if not tasks:
            return (
                f"今天还没有排任务。去「学习计划」生成计划，我会按知识点权重、掌握度和剩余 {remain} 天自动排入。",
                ["生成 7 天计划"],
                _actions({"label": "去学习计划", "path": "/plan"}),
            )
        first = pending[0] if pending else tasks[0]
        lines = "；".join(
            f"{task.title}（{task.duration_min} 分钟，{task.status == 'done' and '已完成' or '待完成'}）"
            for task in tasks[:5]
        )
        return (
            f"今天共 {len(tasks)} 个任务，还剩 {len(pending)} 个待完成，约 "
            f"{sum(task.duration_min for task in pending)} 分钟。{lines}。"
            f"建议先做「{first.title}」。",
            ["开始专注", "我的薄弱点", "考我一下"],
            _actions(
                {
                    "label": "开始强制学习",
                    "path": "/today",
                    "query": {"tab": "focus", "task": first.id},
                },
                {"label": "回到今日总览", "path": "/today"},
            ),
        )

    if has("复习", "遗忘", "间隔"):
        return (
            "复习按 1 / 2 / 4 / 7 / 15 天的间隔安排，答错会回到 1 天重新开始。"
            "今天优先复习到期且掌握度低于 0.5 的知识点，效果最好。",
            ["打开闪卡", "我的薄弱点"],
            _actions({"label": "去闪卡复习", "path": "/today", "query": {"tab": "flash"}}),
        )

    if has("错题", "错因", "为什么错"):
        if not mistakes:
            return (
                "近 7 天还没有错题记录。做错的题及时录入，我会按四类错因给出补救建议。",
                ["录入错题"],
                _actions({"label": "去错题本", "path": "/practice", "query": {"tab": "mistakes"}}),
            )
        stats = {}
        for mistake in mistakes:
            stats[mistake.category_label] = stats.get(mistake.category_label, 0) + 1
        detail = "、".join(f"{label} {count} 道" for label, count in stats.items())
        return (
            f"近 7 天共 {len(mistakes)} 道错题：{detail}。"
            "「方法不会」优先看解题步骤，「概念不清」优先重读定义，「粗心」做检查清单。",
            ["查看错题本", "考我薄弱点"],
            _actions({"label": "打开错题本", "path": "/practice", "query": {"tab": "mistakes"}}),
        )

    if has("计划", "排期", "来得及"):
        return (
            f"当前目标是「{goal.exam_name}」，还剩 {remain} 天，每天 {goal.daily_minutes} 分钟。"
            "计划由优先级公式排程，落后会自动顺延，错题增多会自动插入补救任务。",
            ["生成计划", "今天学什么"],
            _actions({"label": "打开学习计划", "path": "/plan"}),
        )

    if has("坚持", "拖延", "不想学", "累", "焦虑"):
        return (
            "先从最小的任务开始，告诉自己只做 10 分钟。启动比完美更重要。"
            "连续落后时，系统会把每日任务从 3 个降到 2 个，先把节奏稳住。",
            ["开始 10 分钟专注", "今天学什么"],
            _actions({"label": "开始专注", "path": "/today", "query": {"tab": "focus"}}),
        )

    return (
        f"别只问笼统建议。你可以直接让我「考我一下」、问「写作怎么练」，"
        f"或说一个薄弱点。当前「{goal.exam_name}」还剩 {remain} 天，今天有 {len(pending)} 个待完成任务。",
        ["考我一下", "写作怎么练", "今天学什么", "我的薄弱点"],
        _actions(
            {"label": "立刻练薄弱点", "path": "/today", "query": {"tab": "quiz", "kp": weak_id or "", "count": 3}},
            {"label": "开始专注", "path": "/today", "query": {"tab": "focus"}},
        ),
    )


async def answer_question(
    db: Session, user: User, goal: Optional[Goal], question: str, today: Optional[date] = None
) -> dict:
    answer, suggestions, actions = build_rule_answer(db, user, goal, question, today)
    source = "rule"
    if llm.available and goal:
        system = (
            "你是学迹学习教练（苏格拉底式）。基于给定事实回答，120 字以内，"
            "保留所有数字，不得编造任务或数据。先给可执行下一步，再留一个追问。"
            "不要空泛鼓励。只输出中文回答。"
        )
        prompt = f"用户问题：{question}\n可用事实：{answer}"
        text = await llm.chat(system, prompt, temperature=0.4, max_tokens=360)
        answer, source = _accept_model_text(text, answer)
    return {
        "answer": answer,
        "source": source,
        "suggestions": suggestions,
        "actions": actions,
    }


_FOLLOWUP_CUES = ("为什么", "为何", "然后", "继续", "详细", "具体", "展开", "什么意思", "怎么做", "再说", "接着")


def is_followup(question: str) -> bool:
    text = (question or "").strip()
    if not text:
        return False
    if text in ("为什么", "为何", "然后呢", "继续", "展开", "具体一点", "怎么做", "再说一遍", "接着说"):
        return True
    return len(text) <= 16 and any(cue in text for cue in _FOLLOWUP_CUES)


def _followup_reason(question: str) -> str:
    text = question or ""
    if any(word in text for word in ("今天", "学什么", "任务", "安排", "干什么")):
        return "这些任务按知识点权重、当前掌握度和距考试天数排出来，所以先做还没完成的。"
    if any(word in text for word in ("薄弱", "弱项", "短板", "最差")):
        return "它们的掌握度最低，先补这里，后面的练习才不会反复错在同一处。"
    if any(word in text for word in ("几天", "倒计时", "多久")):
        return "剩余天数会提高复习比重，离考试越近，复习会排得更密。"
    if any(word in text for word in ("错题", "错因")):
        return "错因决定补法：方法不会先看步骤，概念不清先回到定义。"
    if any(word in text for word in ("复习", "间隔", "遗忘")):
        return "答错会把复习间隔拉回 1 天，到期且不稳的内容要先复习。"
    return "这个结论来自你已经产生的学习记录。"


def rule_answer_with_history(
    db: Session,
    user: User,
    goal: Optional[Goal],
    question: str,
    history: Optional[list] = None,
    today: Optional[date] = None,
) -> dict:
    """把追问接回上一问的事实，避免连续对话丢失上下文。"""
    prior = [item for item in (history or []) if str(item.get("text") or "").strip()]
    asked = (question or "").strip()
    follow = False
    last_user = ""
    last_coach = ""
    if is_followup(asked) and prior:
        for item in reversed(prior):
            text = str(item.get("text") or "").strip()
            if item.get("role") == "user" and text and not last_user:
                last_user = text
            if item.get("role") == "coach" and text and not last_coach:
                last_coach = text
            if last_user and last_coach:
                break
        if last_user:
            follow = True
    base_question = last_user if follow else asked
    answer, suggestions, actions = build_rule_answer(db, user, goal, base_question, today)
    if follow:
        brief = (last_coach or answer).strip().replace("\n", " ")
        if len(brief) > 80:
            brief = brief[:80] + "…"
        answer = f"接着上一问「{last_user}」。上一轮是：{brief} {_followup_reason(last_user)}"
    return {
        "answer": answer,
        "source": "rule",
        "suggestions": suggestions[:4],
        "actions": actions[:3],
        "followup": follow,
    }


async def answer_with_history(
    db: Session,
    user: User,
    goal: Optional[Goal],
    question: str,
    history: Optional[list] = None,
    today: Optional[date] = None,
) -> dict:
    ruled = rule_answer_with_history(db, user, goal, question, history, today)
    answer = ruled["answer"]
    source = "rule"
    if llm.available and goal:
        lines = []
        for item in (history or [])[-8:]:
            who = "学生" if item.get("role") == "user" else "教练"
            lines.append(f"{who}：{str(item.get('text') or '')[:200]}")
        system = (
            "你是学迹学习教练（苏格拉底式）。基于事实和对话回答，120 字以内，"
            "保留数字，不得编造。先给可执行下一步，再留一个追问。禁止空话。只输出中文。"
        )
        prompt = (
            "对话记录：\n"
            + ("\n".join(lines) if lines else "（没有更早的对话）")
            + f"\n当前问题：{question}\n可用事实：{answer}"
        )
        text = await llm.chat(system, prompt, temperature=0.4, max_tokens=360)
        answer, source = _accept_model_text(text, answer)
    ruled["answer"] = answer
    ruled["source"] = source
    return ruled