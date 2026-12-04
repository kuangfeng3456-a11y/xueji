"""考点对齐：模型出题后用确定性规则验收，对不上就拒绝。

做法来自公开的出题流水线（quizforge 的确定性检查、docs-to-quiz 的验收门）：
先规定这个知识点必须是什么题型，生成后再检查；检查失败把原因送回重写。
不通过的题不能发给学生，也不能用内置题库顶上。
"""
from __future__ import annotations

import re
from typing import Dict, Optional

_WRITE = re.compile(r"\b(write|rewrite|outline|compose|draft)\b", re.I)
_WHICH = re.compile(r"which (sentence|of the following|option)\b", re.I)
_DIALOGUE = re.compile(r"(^|\n)\s*(M|W|Man|Woman|Speaker)\s*:", re.I)
_CJK = re.compile(r"[\u4e00-\u9fff]")


def _mcq_issue(item: Dict) -> str:
    """阅读/听力必须是四选一；开放作答或选项残缺都算不对齐。"""
    fmt = str(item.get("format") or "choice")
    if fmt in {"writing", "translation"}:
        return "材料理解题被出成了开放作答"
    options = item.get("options") or []
    if not isinstance(options, list) or len(options) != 4:
        return "材料理解题必须恰好 4 个选项"
    cleaned = [str(option or "").strip() for option in options]
    if any(len(option) < 1 for option in cleaned):
        return "材料理解题选项不能为空"
    if len({option.casefold() for option in cleaned}) != 4:
        return "材料理解题选项不能重复"
    answer_index = item.get("answer_index")
    if not isinstance(answer_index, int) or isinstance(answer_index, bool) or not 0 <= answer_index < 4:
        # 发给前端的视图可能不带答案下标；有完整选项即可
        if "answer_index" in item:
            return "材料理解题缺少有效正确答案下标"
    return ""


def _option_grounded(item: Dict, passage: str) -> str:
    """正确答案应能在篇章中找到支撑词（DeepTutor/quizforge 式 grounding 弱校验）。"""
    options = item.get("options") or []
    answer_index = item.get("answer_index")
    if not isinstance(answer_index, int) or not 0 <= answer_index < len(options):
        return ""
    correct = str(options[answer_index] or "")
    passage_key = " ".join(passage.casefold().split())
    tokens = [tok for tok in re.findall(r"[A-Za-z]{4,}", correct.casefold()) if tok not in _STOP]
    if not tokens:
        return ""
    hits = sum(1 for tok in tokens if tok in passage_key)
    if hits == 0 and len(tokens) >= 2:
        return "正确答案无法在篇章中找到支撑"
    return ""


_STOP = {
    "that",
    "this",
    "with",
    "from",
    "have",
    "been",
    "were",
    "will",
    "would",
    "could",
    "should",
    "about",
    "there",
    "their",
    "which",
    "while",
    "where",
    "when",
    "what",
    "into",
    "over",
    "under",
    "after",
    "before",
    "because",
    "through",
    "during",
    "among",
    "other",
    "others",
    "more",
    "most",
    "such",
    "than",
    "then",
    "them",
    "they",
    "also",
    "only",
    "just",
    "like",
    "make",
    "made",
    "many",
    "much",
    "some",
    "same",
    "very",
}


def kind_of(name: Optional[str]) -> str:
    """CET 模块题型。阅读三种不能混成同一种四选一。"""
    text = str(name or "")
    if any(hint in text for hint in ("写作", "作文", "议论文", "常用句型", "小作文", "大作文")):
        return "writing"
    if any(hint in text for hint in ("听力", "短对话", "长对话", "听写", "听辨", "新闻")):
        return "listening"
    if any(hint in text for hint in ("选词填空", "词汇理解", "完形")):
        return "cloze"
    if "长篇阅读" in text or "信息匹配" in text or "段落匹配" in text:
        return "matching"
    if "仔细阅读" in text or text.strip() == "阅读":
        return "careful"
    if "阅读" in text:
        return "careful"
    if any(hint in text for hint in ("翻译", "中国文化", "传统文化")):
        return "translation"
    if "句子结构" in text:
        return "translation"
    if any(hint in text for hint in ("词汇", "熟词", "高频词")):
        return "vocabulary"
    if any(hint in text for hint in ("语法", "从句", "非谓语", "时态")):
        return "grammar"
    return "choice"


def contract(name: str) -> str:
    """写进提示词的题型合同：点这个知识点只能出这种题。"""
    kind = kind_of(name)
    rules = {
        "writing": (
            f"知识点「{name}」是写作产出题，不是选择题。"
            "question 必须用英文要求学生自己写（Write / Rewrite / Outline），"
            "禁止 Which sentence、禁止四个选项。"
            "写作：写含论点的段落；议论文结构：写提纲或让步段；常用句型：用指定句型造句。"
        ),
        "listening": (
            f"知识点「{name}」只能出听力理解四选一。"
            "短对话：2-4 轮对话 + 1-2 题；长对话：多轮对话 + 题；听力篇章/新闻：独白或新闻稿 + 题。"
            "必须先有 audio_script，题干不能抄原文，每题恰好 4 个英文选项。"
        ),
        "cloze": (
            f"知识点「{name}」只能出选词填空（Banked Cloze）。"
            "一篇挖空短文 + 词库（选项多于空数），每空从词库选一个词，词不可重复使用。"
            "禁止四选一阅读理解，禁止开放写作。"
        ),
        "matching": (
            f"知识点「{name}」只能出长篇阅读段落匹配。"
            "若干标了 A/B/C… 的段落，每题是一句陈述，选项是段落字母。"
            "禁止主旨四选一，禁止开放作答。"
        ),
        "careful": (
            f"知识点「{name}」只能出仔细阅读四选一。"
            "完整英文篇章 + 主旨/细节/推断/词义题，每题恰好 4 个英文选项，答案必须能在文中定位。"
            "禁止选词填空、禁止段落匹配、禁止开放作答。"
        ),
        "reading": (
            f"知识点「{name}」只能出仔细阅读式四选一。"
            "必须基于完整英文篇章，每题恰好 4 个选项。"
        ),
        "translation": (
            f"知识点「{name}」只能出中译英开放作答题，禁止四选一。"
            "输出 format=translation；question 用英文指令 Translate the following…，"
            "并给出完整中文原句 source_text；另给 reference_translation 参考译文。"
            "options 必须为空数组，answer_index=-1。"
            "中国文化题原句须含具体文化内容（节日、历史、艺术），不能问它属于哪个模块。"
        ),
        "vocabulary": (
            f"知识点「{name}」只能考词义、搭配或熟词僻义。"
            "题干要出现被考的词。禁止考从句、倒装、非谓语等语法结构。"
        ),
        "grammar": (
            f"知识点「{name}」只能考该语法点。"
            "题干用 ______ 留空，或明确问这个语法结构。禁止改成词汇释义题或写作题。"
        ),
    }
    return rules.get(kind) or (
        f"题目必须且只能考查「{name}」本身，kp_name 必须等于「{name}」，不能改考别的模块。"
    )


def alignment_issue(name: str, item: Dict) -> str:
    """返回空字符串表示这道题和知识点对得上。"""
    kind = kind_of(name)
    question = str(item.get("question") or "")
    material = item.get("material") or {}
    if not question.strip():
        return "题干为空"
    if kind == "writing":
        if item.get("format") != "writing":
            return "写作被出成了选择题"
        if _WHICH.search(question):
            return "题干仍是 Which sentence 式选择题"
        if not _WRITE.search(question):
            return "题干没有要求学生动笔写"
        return ""
    if kind == "listening":
        mcq_issue = _mcq_issue(item)
        if mcq_issue:
            return mcq_issue
        script = str(material.get("audio_script") or "")
        blob = question + "\n" + script
        if material.get("kind") == "listening" and len(script.split()) >= 20:
            return ""
        if _DIALOGUE.search(blob):
            return ""
        return "听力题没有对话或独白"
    if kind in {"reading", "careful"}:
        mcq_issue = _mcq_issue(item)
        if mcq_issue:
            return mcq_issue
        if material.get("kind") in {"cloze", "matching"}:
            return "仔细阅读被出成了选词填空或段落匹配"
        content = str(material.get("content") or "")
        if material.get("kind") == "passage" and len(content.split()) >= 40:
            grounded = _option_grounded(item, content)
            if grounded:
                return grounded
            return ""
        if len(question.split()) >= 40:
            return "阅读题缺少独立篇章材料"
        return "阅读题没有文章"
    if kind == "cloze":
        if material.get("kind") != "cloze":
            return "选词填空缺少挖空篇章"
        content = str(material.get("content") or "")
        if not re.search(r"_{2,}|\(\d+\)|blank", content, re.I):
            return "选词填空篇章没有空位"
        options = item.get("options") or []
        if len(options) < 6:
            return "选词填空词库不足"
        answer_index = item.get("answer_index")
        if not isinstance(answer_index, int) or not 0 <= answer_index < len(options):
            return "选词填空答案下标无效"
        return ""
    if kind == "matching":
        if material.get("kind") != "matching":
            return "长篇阅读缺少分段材料"
        paragraphs = material.get("paragraphs") or []
        if len(paragraphs) < 4:
            return "长篇阅读段落太少"
        options = [str(option).strip() for option in (item.get("options") or [])]
        if len(options) < 4 or not all(1 <= len(option) <= 3 for option in options):
            return "长篇阅读选项必须是段落字母"
        return ""
    if kind == "translation":
        if item.get("format") != "translation":
            return "翻译被出成了选择题"
        options = item.get("options") or []
        if len(options) >= 2:
            return "翻译题带了选项，应改为开放作答"
        source = str(item.get("source_text") or "")
        blob = question + "\n" + source
        if "中国文化" in str(name) or "传统文化" in str(name):
            if not (
                _CJK.search(blob)
                or re.search(
                    r"festival|opera|great wall|invention|dynasty|confucius", blob, re.I
                )
            ):
                return "中国文化题没有考具体文化内容"
        if not _CJK.search(blob):
            return "翻译题没有中文原句"
        if not re.search(r"\btranslate\b|\btranslation\b", question, re.I) and "译" not in question:
            return "题干没有要求学生翻译"
        return ""
    if kind == "vocabulary":
        if re.search(r"\b(mean|means|closest|synonym|phrase|word)\b", question, re.I):
            return ""
        return "词汇题没有考查词义或搭配"
    if kind == "grammar":
        if "______" in question or re.search(r"\b(blank|grammatically|clause)\b", question, re.I):
            return ""
        return "语法题没有针对该语法点留空或提问"
    return ""
