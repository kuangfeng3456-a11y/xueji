"""材料型题目：阅读理解（篇章 + 多题）与听力理解（音频 + 题干）。

普通单选题是「一句话题干 + 四个选项」，用来考英语阅读/听力并不成立：
- 阅读真题是「一篇完整文章 + 若干道针对文章的题」；
- 听力真题是「先听音频，再回答题干」，原文不能提前看到。

这里按知识点类型判断该出哪种材料题，并让同一次出题的若干小题共享同一份材料。
材料仍然由模型实时生成（走真实网络接口），校验不过就返回空，由上层回落到普通题。
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from ..models import KnowledgePoint

# 听力类：必须先听音频
LISTENING_HINTS = (
    "听力",
    "短对话",
    "长对话",
    "听力篇章",
    "听写",
    "听辨",
)

# 阅读类：必须给完整文章
PASSAGE_HINTS = (
    "阅读",
    "仔细阅读",
    "长篇阅读",
    "深度阅读",
    "篇章阅读",
    "选词填空",
)

# 材料长度下限（词）
MIN_PASSAGE_WORDS = 150
MIN_LISTENING_WORDS = 80


def material_kind(point_names: List[str], exam_name: str) -> Optional[str]:
    """判断这组知识点该出哪种材料题；不属于材料题型返回 None。

    阅读按 CET 拆开：选词填空 / 长篇匹配 / 仔细阅读，不能都出成主旨四选一。
    """
    names = [name or "" for name in point_names]
    if not names:
        return None
    if any("选词" in name or "完形" in name or "词汇理解" in name for name in names):
        return "cloze"
    if any("长篇" in name or "匹配" in name for name in names):
        return "matching"
    if not any(
        hint in name
        for name in names
        for hint in PASSAGE_HINTS + LISTENING_HINTS
    ):
        return None
    listening = sum(1 for name in names if any(h in name for h in LISTENING_HINTS))
    passage = sum(1 for name in names if any(h in name for h in PASSAGE_HINTS))
    if listening and not passage:
        return "listening"
    if passage and not listening:
        return "passage"
    return "listening" if listening > passage else "passage"


def system_prompt(kind: str) -> str:
    if kind == "cloze":
        return (
            "你是大学英语四级选词填空命题老师。只输出 JSON："
            '{"material":{"title":"英文标题","content":"带空位的英文短文，空位写成 ____(1) ____(2)",'
            '"bank":["word1","word2"]},"questions":[{"question":"Choose the best word for blank (1).","options":["与 bank 相同的词"],'
            '"answer_index":0,"explanation":"中文，说明词性与语境","kp_name":"知识点"}]}。'
            "短文 160-220 词，3-5 个空；bank 比空多 4 个干扰词，含同词根不同词性。"
            "每道 question 的 options 必须等于完整 bank，answer_index 指向该空的正确词，各空答案不能重复。"
            "禁止四选一阅读理解。只输出 JSON。"
        )
    if kind == "matching":
        return (
            "你是大学英语四级长篇阅读命题老师。只输出 JSON："
            '{"material":{"title":"英文标题","paragraphs":[{"label":"A","text":"段落英文"}]},'
            '"questions":[{"question":"一句英文陈述","options":["A","B","C","D","E","F"],'
            '"answer_index":0,"explanation":"中文，指出同义改写","kp_name":"知识点"}]}。'
            "6-8 个段落，每段 40-70 词；3-4 道陈述，每句信息只对应一个段落，options 是全部段落字母。"
            "禁止主旨四选一。只输出 JSON。"
        )
    if kind == "listening":
        return (
            "你是大学英语四级命题老师，负责出一道听力理解题组。输出 JSON："
            '{"material":{"title":"短标题","audio_script":"听力原文（英文对话或短文）"},'
            '"questions":[{"question":"英文题干","options":["A","B","C","D"],'
            '"answer_index":0,"explanation":"中文解析，不超过40字","kp_name":"知识点名称",'
            '"option_reasons":["","典型误解","典型误解","典型误解"],'
            '"distractor_causes":[null,"concept","method","careless"]}]}。'
            "要求：audio_script 是一段真实的英语听力材料（短对话 2-3 轮，或 100-180 词短文），"
            "语言自然、有具体细节（时间、地点、数字、态度），必须写成可直接朗读的连续文本，"
            "不要写说话人标签以外的任何说明，不要出现中文；"
            "questions 要考听力理解（主旨、细节、推断、说话人态度），"
            "题干只描述问题本身，绝不能把听力原文抄进题干或选项；"
            "每题恰好 4 个选项、只有一个正确答案，干扰项必须是听力中容易混淆的信息；"
            "kp_name 必须来自给定知识点。只输出 JSON。"
        )
    return (
        "你是大学英语四级仔细阅读（Careful Reading）命题老师。输出 JSON："
        '{"material":{"title":"英文标题","content":"英文文章正文"},'
        '"questions":[{"question":"英文题干","options":["选项A","选项B","选项C","选项D"],'
        '"answer_index":0,"explanation":"中文解析，不超过40字","kp_name":"知识点名称",'
        '"option_reasons":["","典型误解","典型误解","典型误解"],'
        '"distractor_causes":[null,"concept","method","careless"]}]}。'
        "硬性要求（对齐 CET-4 仔细阅读 / DeepTutor 式 grounding）："
        "1) content 必须是 180-260 词完整英语文章，3-4 段，有主旨与可定位细节，不要中文；"
        "2) 每题必须是四选一选择题：options 长度恒为 4，全是英文，互不重复；"
        "禁止开放作答、禁止让学生打字写主旨、禁止空 options；"
        "3) questions 必须全部能且只能由这篇 content 回答，覆盖主旨、细节、推断、词义；"
        "4) 正确答案的关键信息必须能在原文定位；干扰项用文中易混细节，不要超文常识；"
        "5) kp_name 必须来自给定知识点。只输出 JSON。"
    )


def user_prompt(kind: str, names: List[str], count: int, policy: str) -> str:
    label = {
        "listening": "听力材料",
        "cloze": "选词填空短文和词库",
        "matching": "长篇阅读分段材料",
    }.get(kind, "仔细阅读文章")
    return (
        f"知识点：{'、'.join(names)}。\n"
        f"请生成 1 份{label}，并基于它出 {count} 道题。\n"
        f"{policy}"
    )


def parse_material(raw: object, kind: str) -> Optional[Dict]:
    """校验并规整材料；不合格返回 None（上层回落到普通题）。"""
    if not isinstance(raw, dict):
        return None
    title = str(raw.get("title") or "").strip()[:120]
    if kind == "cloze":
        content = str(raw.get("content") or "").strip()
        bank = [str(word).strip() for word in (raw.get("bank") or []) if str(word).strip()]
        words = len(content.split())
        if words < 80 or len(bank) < 6:
            return None
        return {
            "kind": "cloze",
            "title": title or "Banked Cloze",
            "content": content[:5000],
            "bank": bank[:16],
            "word_count": words,
        }
    if kind == "matching":
        paragraphs = []
        for item in raw.get("paragraphs") or []:
            if not isinstance(item, dict):
                continue
            label = str(item.get("label") or "").strip()[:3]
            text = str(item.get("text") or "").strip()
            if label and len(text.split()) >= 12:
                paragraphs.append({"label": label, "text": text[:800]})
        if len(paragraphs) < 4:
            return None
        content = "\n\n".join(f"[{item['label']}] {item['text']}" for item in paragraphs)
        return {
            "kind": "matching",
            "title": title or "Paragraph Matching",
            "paragraphs": paragraphs[:12],
            "content": content[:8000],
            "word_count": len(content.split()),
        }
    if kind == "listening":
        script = str(raw.get("audio_script") or raw.get("content") or "").strip()
        words = len(script.split())
        if words < MIN_LISTENING_WORDS:
            return None
        return {
            "kind": "listening",
            "title": title or "Listening Comprehension",
            "audio_script": script[:4000],
            "word_count": words,
        }
    content = str(raw.get("content") or "").strip()
    words = len(content.split())
    if words < MIN_PASSAGE_WORDS:
        return None
    return {
        "kind": "passage",
        "title": title or "Reading Comprehension",
        "content": content[:6000],
        "word_count": words,
    }


def public_material(material: Optional[Dict]) -> Optional[Dict]:
    """给前端的材料视图。

    听力材料不给可直接展示的原文段落，只给朗读脚本与词数；
    原文在交卷后随解析一起返回，避免"先读原文再当听力做"。
    """
    if not material:
        return None
    if material.get("kind") == "listening":
        return {
            "id": material.get("id"),
            "kind": "listening",
            "title": material.get("title"),
            "audio_script": material.get("audio_script"),
            "word_count": material.get("word_count"),
        }
    view = {
        "id": material.get("id"),
        "kind": material.get("kind") or "passage",
        "title": material.get("title"),
        "content": material.get("content"),
        "word_count": material.get("word_count"),
    }
    if material.get("bank"):
        view["bank"] = material.get("bank")
    if material.get("paragraphs"):
        view["paragraphs"] = material.get("paragraphs")
    return view
