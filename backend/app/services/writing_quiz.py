"""写作练习题：随堂测选「写作 / 议论文结构 / 常用句型」时出真正的写作任务。

选择题只能考写作知识，不能练写作。这里按知识点给出短写作提示，
学生交英文作答，再按词数与模型评语给分。
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional

from .. import llm
from ..models import KnowledgePoint

WRITING_HINTS = (
    "写作",
    "作文",
    "议论文",
    "常用句型",
    "小作文",
    "大作文",
)

PROMPTS: Dict[str, List[Dict]] = {
    "写作": [
        {
            "question": (
                "Write a short argumentative paragraph (120–150 words) on this topic:\n"
                "Should universities require all students to take a writing course?\n"
                "State your claim, give two reasons with brief examples, and end with a conclusion."
            ),
            "hint": "先写论点句，再写两段理由，最后一句收束。",
            "min_words": 110,
            "focus": "claim_reason_conclusion",
        },
        {
            "question": (
                "Write a short essay opening (80–100 words) about online learning.\n"
                "Include a hook, background, and a clear thesis statement at the end."
            ),
            "hint": "引言末句必须是可论证的 thesis。",
            "min_words": 70,
            "focus": "introduction_thesis",
        },
        {
            "question": (
                "Write a concluding paragraph (70–90 words) for an essay arguing that "
                "cities should expand public transport.\n"
                "Restate the claim and leave a forward-looking closing sentence."
            ),
            "hint": "不要引入新论据，用 In short / Therefore 收束。",
            "min_words": 60,
            "focus": "conclusion",
        },
    ],
    "议论文结构": [
        {
            "question": (
                "Outline an argumentative essay on: Is remote work better for productivity?\n"
                "Write 4 short English sentences: thesis, reason 1, reason 2, and a concession."
            ),
            "hint": "四句分别对应论点、理由一、理由二、让步。",
            "min_words": 40,
            "focus": "outline_structure",
        },
        {
            "question": (
                "Write one body paragraph (90–120 words) that first concedes a weakness of "
                "online classes, then refutes it with evidence."
            ),
            "hint": "用 Admittedly / However 完成让步再反驳。",
            "min_words": 80,
            "focus": "concession_refutation",
        },
        {
            "question": (
                "Write a topic sentence and two supporting sentences about why sleep matters "
                "for exam performance."
            ),
            "hint": "第一句是主题句，后两句提供证据或例子。",
            "min_words": 35,
            "focus": "topic_sentence",
        },
    ],
    "常用句型": [
        {
            "question": (
                "Rewrite the idea below into ONE sentence using “Not until … did …”.\n"
                "Idea: He realized the value of teamwork only after he failed the group project."
            ),
            "hint": "句首 Not until，主句部分倒装。",
            "min_words": 10,
            "focus": "not_until",
        },
        {
            "question": (
                "Write 2–3 sentences about environmental protection, using at least one of these patterns:\n"
                "It is high time that … / With … done, … / It was … that …"
            ),
            "hint": "至少用上一个指定句型。",
            "min_words": 25,
            "focus": "sentence_patterns",
        },
        {
            "question": (
                "Combine the two ideas into one complex sentence with a concessive clause "
                "(Although / While / Admittedly):\n"
                "1) Online courses are flexible.\n"
                "2) Many students still struggle with self-discipline."
            ),
            "hint": "写成一句带让步从句的完整句。",
            "min_words": 12,
            "focus": "concession_clause",
        },
    ],
}


def is_writing_point(name: Optional[str]) -> bool:
    text = str(name or "")
    return any(hint in text for hint in WRITING_HINTS)


def prompt_bank_for(name: str) -> List[Dict]:
    text = str(name or "")
    if "议论文" in text or "结构" in text:
        return PROMPTS["议论文结构"]
    if "句型" in text or "句式" in text:
        return PROMPTS["常用句型"]
    return PROMPTS["写作"]


def build_writing_questions(points: List[KnowledgePoint], count: int) -> List[dict]:
    """按知识点轮换写作提示，返回 format=writing 的题目。"""
    count = max(1, min(int(count or 1), 3))
    items: List[dict] = []
    for index in range(count):
        point = points[index % len(points)]
        bank = prompt_bank_for(point.name)
        prompt = bank[index % len(bank)]
        items.append(
            {
                "question": prompt["question"],
                "options": [],
                "answer_index": -1,
                "explanation": prompt.get("hint") or "",
                "option_reasons": [],
                "distractor_causes": [],
                "kp_name": point.name,
                "kp_id": point.id,
                "source": "写作练习",
                "format": "writing",
                "hint": prompt.get("hint") or "",
                "min_words": int(prompt.get("min_words") or 60),
                "focus": prompt.get("focus") or "writing",
                "difficulty": min(4, index + 2),
            }
        )
    return items


def _word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", text or ""))


async def grade_writing_answer(question: dict, answer: str) -> dict:
    """批改一篇短写作：先看词数，再尽量用模型给分数与评语。"""
    text = (answer or "").strip()
    min_words = int(question.get("min_words") or 60)
    words = _word_count(text)
    if not text:
        return {
            "passed": False,
            "score": 0,
            "chosen": "未作答",
            "correct": f"至少约 {min_words} 词的英文写作",
            "explanation": "没有提交作文内容。",
            "category": "method",
            "category_label": "方法不会",
            "misconception": "",
        }
    if words < max(8, min_words // 2):
        return {
            "passed": False,
            "score": max(10, round(words / max(min_words, 1) * 40)),
            "chosen": text[:240],
            "correct": f"建议不少于 {min_words} 词",
            "explanation": f"当前约 {words} 词，篇幅偏短，先把论点与理由写完整。",
            "category": "method",
            "category_label": "方法不会",
            "misconception": "篇幅不足",
        }

    score = 60
    explanation = question.get("hint") or "已按写作要求完成。"
    category = "concept"
    label = "概念不清"
    if llm.available:
        data = await llm.chat_json(
            "你是大学英语四级写作阅卷老师。只输出 JSON："
            '{"score":0,"passed":false,"feedback":"中文评语，80字内",'
            '"category":"concept|method|careless|time"}。'
            "score 为 0-100；达到任务要求且语言基本通顺则 passed=true 且 score>=60；"
            "严重跑题、几乎全是中文、或未完成结构则 passed=false。",
            (
                f"写作任务：\n{question.get('question')}\n\n"
                f"最低词数约 {min_words}，学生实际约 {words} 词。\n"
                f"学生作文：\n{text[:1800]}"
            ),
            max_tokens=280,
        )
        if isinstance(data, dict):
            try:
                score = max(0, min(100, int(data.get("score", score))))
            except (TypeError, ValueError):
                score = 60 if words >= min_words else 45
            explanation = str(data.get("feedback") or explanation)[:240]
            passed = bool(data.get("passed")) if "passed" in data else score >= 60
            raw_cat = str(data.get("category") or "")
            if raw_cat in {"concept", "method", "careless", "time"}:
                category = raw_cat
        else:
            passed = words >= min_words
            score = 72 if passed else 48
            explanation = "模型评阅暂不可用，已按词数与完成度粗评。"
    else:
        passed = words >= min_words
        score = 70 if passed else 45
        explanation = (
            f"作文约 {words} 词。"
            + ("达到篇幅要求，结构可再检查论点与衔接。" if passed else f"建议写到约 {min_words} 词以上。")
        )

    labels = {
        "concept": "概念不清",
        "method": "方法不会",
        "careless": "粗心",
        "time": "时间不够",
    }
    label = labels.get(category, "概念不清")
    return {
        "passed": passed,
        "score": score,
        "chosen": text[:400],
        "correct": "按提示完成英文写作，并满足结构要求",
        "explanation": explanation,
        "category": category if not passed else "concept",
        "category_label": label if not passed else "概念不清",
        "misconception": "" if passed else explanation,
    }
