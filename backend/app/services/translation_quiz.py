"""翻译练习：中译英开放作答 + 四六级档次批改。

对齐公开写译训练口径（如 CET_assistant / ai-cet-trans）：
翻译不是四选一；学生看中文原句写英文译文，按
faithful / vocab / grammar / fluency 打分后折成百分制。
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional

from .. import llm
from ..models import KnowledgePoint

TRANSLATION_HINTS = ("翻译", "中国文化", "传统文化", "句子结构")

# 练习用短句库：仅作模型不可用或验收不足时的本地兜底，不冒充真题。
SENTENCE_BANK: List[Dict] = [
    {
        "source": "他每天坐地铁上班。",
        "reference": "He takes the subway to work every day.",
        "hint": "注意 takes the subway / by subway 的搭配与冠词。",
        "min_words": 6,
        "topic": "交通出行",
    },
    {
        "source": "随着科技的发展，人们的生活方式发生了巨大变化。",
        "reference": "With the development of science and technology, people's lifestyles have changed dramatically.",
        "hint": "可用 With the development of… 作状语；lifestyles 注意复数。",
        "min_words": 10,
        "topic": "科技生活",
    },
    {
        "source": "中国传统节日春节通常在一月或二月。",
        "reference": "The traditional Chinese festival Spring Festival usually falls in January or February.",
        "hint": "节日名可保留 Spring Festival；falls in 表时间落在某月。",
        "min_words": 10,
        "topic": "中国文化",
    },
    {
        "source": "许多大学生利用假期参加社会实践活动。",
        "reference": "Many college students take part in social practice activities during the holidays.",
        "hint": "take part in / participate in；during the holidays。",
        "min_words": 10,
        "topic": "校园生活",
    },
    {
        "source": "保护环境是我们每个人的责任。",
        "reference": "Protecting the environment is every one of our responsibilities.",
        "hint": "动名词作主语；responsibility 可数/不可数均可，注意一致。",
        "min_words": 7,
        "topic": "环保",
    },
    {
        "source": "高铁已经把中国的许多大城市连接起来。",
        "reference": "High-speed railways have connected many big cities in China.",
        "hint": "现在完成时；connect A with/to B 或 have connected…",
        "min_words": 8,
        "topic": "社会发展",
    },
]


def is_translation_point(name: Optional[str]) -> bool:
    text = str(name or "")
    return any(hint in text for hint in TRANSLATION_HINTS)


def _prompt_for(source: str, topic: str = "") -> str:
    topic_line = f"（主题：{topic}）" if topic else ""
    return (
        f"Translate the following Chinese sentence into English{topic_line}:\n"
        f"{source.strip()}"
    )


def build_translation_questions(points: List[KnowledgePoint], count: int) -> List[dict]:
    """本地句库兜底：返回 format=translation 的开放作答翻译题。"""
    count = max(1, min(int(count or 1), 5))
    items: List[dict] = []
    for index in range(count):
        point = points[index % len(points)]
        bank = SENTENCE_BANK
        if "文化" in point.name:
            bank = [item for item in SENTENCE_BANK if item["topic"] == "中国文化"] or SENTENCE_BANK
        entry = bank[index % len(bank)]
        items.append(
            {
                "question": _prompt_for(entry["source"], entry.get("topic") or ""),
                "source_text": entry["source"],
                "reference_translation": entry["reference"],
                "options": [],
                "answer_index": -1,
                "explanation": entry.get("hint") or "",
                "option_reasons": [],
                "distractor_causes": [],
                "kp_name": point.name,
                "kp_id": point.id,
                "source": "翻译练习",
                "format": "translation",
                "hint": entry.get("hint") or "",
                "min_words": int(entry.get("min_words") or 6),
                "focus": "zh_en_translation",
                "difficulty": min(4, index + 2),
            }
        )
    return items


def _word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", text or ""))


def _has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


async def grade_translation_answer(question: dict, answer: str) -> dict:
    """批改中译英：CET 写译四维（忠实 6 / 词汇 4 / 语法 3 / 流畅 2）折成百分制。"""
    text = (answer or "").strip()
    source = str(question.get("source_text") or "").strip()
    if not source:
        # 从题干里尽量抽出中文原句
        match = re.search(r"[\u4e00-\u9fff][^\n]*", str(question.get("question") or ""))
        source = match.group(0).strip() if match else ""
    reference = str(question.get("reference_translation") or question.get("correct") or "").strip()
    min_words = int(question.get("min_words") or 6)
    words = _word_count(text)

    if not text:
        return {
            "passed": False,
            "score": 0,
            "chosen": "未作答",
            "correct": reference or "完整英文译文",
            "explanation": "没有提交译文。",
            "category": "method",
            "category_label": "方法不会",
            "misconception": "",
            "dimensions": {},
        }
    if _has_cjk(text) and words < 3:
        return {
            "passed": False,
            "score": 15,
            "chosen": text[:240],
            "correct": reference or "请用英文翻译",
            "explanation": "译文几乎全是中文，请写成英文句子。",
            "category": "method",
            "category_label": "方法不会",
            "misconception": "未用英文作答",
            "dimensions": {},
        }
    if words < max(3, min_words // 2):
        return {
            "passed": False,
            "score": max(10, round(words / max(min_words, 1) * 40)),
            "chosen": text[:240],
            "correct": reference or f"建议不少于 {min_words} 个英文词",
            "explanation": f"当前约 {words} 词，译文过短，先把原句信息译完整。",
            "category": "method",
            "category_label": "方法不会",
            "misconception": "篇幅不足",
            "dimensions": {},
        }

    score = 60
    explanation = question.get("hint") or "已提交译文。"
    category = "concept"
    dimensions = {"faithful": 3, "vocab": 2, "grammar": 2, "fluency": 2}
    passed = False

    if llm.available:
        data = await llm.chat_json(
            "你是大学英语四级翻译阅卷老师。只输出 JSON："
            '{"faithful":0,"vocab":0,"grammar":0,"fluency":0,'
            '"total_score":0,"passed":false,"feedback":"中文评语80字内",'
            '"category":"concept|method|careless|time","revised":"改进译文一句"}。'
            "评分口径（满分 15）：faithful 忠实/完整 0-6，vocab 词汇搭配 0-4，"
            "grammar 语法 0-3，fluency 流畅自然 0-2；total_score 必须等于四维之和。"
            "有错译或漏译时 total_score≤12；语法/搭配/中式英语错误时 ≤12.5；"
            "错误≥5 处时 ≤11。接受合理同义译法，不要只认唯一参考译文。"
            "passed=true 当 total_score≥9（约百分制 60）。"
            "feedback 指出主要问题；revised 给一句改进英文（可与学生译文相近）。",
            (
                f"中文原句：{source or '（见题干）'}\n"
                f"参考译文：{reference or '（无官方参考，请按原意评判）'}\n"
                f"学生译文（约 {words} 词）：\n{text[:1200]}"
            ),
            max_tokens=360,
        )
        if isinstance(data, dict):
            try:
                faithful = max(0, min(6, float(data.get("faithful", 3))))
                vocab = max(0, min(4, float(data.get("vocab", 2))))
                grammar = max(0, min(3, float(data.get("grammar", 2))))
                fluency = max(0, min(2, float(data.get("fluency", 2))))
            except (TypeError, ValueError):
                faithful, vocab, grammar, fluency = 3.0, 2.0, 2.0, 2.0
            dim_sum = faithful + vocab + grammar + fluency
            try:
                total15 = float(data.get("total_score", dim_sum))
            except (TypeError, ValueError):
                total15 = dim_sum
            # 分数自洽：以分项和为准，并套用硬顶
            total15 = min(total15, dim_sum, 15.0)
            score = max(0, min(100, round(total15 / 15 * 100)))
            dimensions = {
                "faithful": round(faithful, 1),
                "vocab": round(vocab, 1),
                "grammar": round(grammar, 1),
                "fluency": round(fluency, 1),
            }
            explanation = str(data.get("feedback") or explanation)[:240]
            if data.get("revised"):
                revised = str(data.get("revised")).strip()
                if revised:
                    explanation = f"{explanation} 改进译：{revised}"[:280]
            passed = bool(data.get("passed")) if "passed" in data else total15 >= 9
            raw_cat = str(data.get("category") or "")
            if raw_cat in {"concept", "method", "careless", "time"}:
                category = raw_cat
            if not reference and data.get("revised"):
                reference = str(data.get("revised")).strip()
        else:
            passed = words >= min_words
            score = 68 if passed else 45
            explanation = "模型评阅暂不可用，已按完整度粗评。"
    else:
        passed = words >= min_words and not (_has_cjk(text) and words < 5)
        score = 65 if passed else 40
        explanation = (
            f"译文约 {words} 词。"
            + ("请对照参考译文检查搭配与时态。" if passed else f"建议写到约 {min_words} 词以上并覆盖原句信息。")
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
        "correct": reference or "完整、自然的英文译文",
        "explanation": explanation,
        "category": category if not passed else "concept",
        "category_label": label if not passed else "概念不清",
        "misconception": "" if passed else explanation,
        "dimensions": dimensions,
    }
