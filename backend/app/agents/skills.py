"""从 skills/*/SKILL.md 加载能力注册表。

答辩时 GET /api/skills 应能枚举仓库里的全部 Skill，而不是手写的子集。
frontmatter 提供 name / agent / version，正文的输入、输出、规则段提供展示字段。
"""

import re
from pathlib import Path

SKILLS_DIR = Path(__file__).resolve().parents[3] / "skills"

# 旧注册表里写明的模型职责。文档没单列时，用统一口径。
LLM_ROLES = {
    "plan-builder": "仅用于润色任务理由，排程由程序规则完成",
    "mistake-diagnosis": "大模型负责语义理解，输出类别做枚举校验，失败回退规则",
    "daily-coach": "可选用大模型生成更自然的表达",
    "weekly-review": "在统计数字不变的前提下生成教练点评",
    "skill-package-builder": "规则负责解析与校验，大模型可辅助把自然语言大纲整理成「模块: 知识点(权重)」",
    "feynman-check": "只辅助判定命中与摘录原句，评分的基准是预置要点",
    "reverse-grader": "负责出题（写题干与带错的步骤），判分由规则完成",
    "error-immunity": "只写题面，输出会被结构校验（选项数、键唯一、诱饵≠正确）挡回，挡不住就重演原题",
}
DEFAULT_LLM_ROLE = "规则负责事实与计分，大模型只负责表达；无 Key 或输出不合规时回退规则"

_SECTION_KEYS = {
    "输入": "inputs",
    "输出": "outputs",
    "规则": "rules",
}


def _split_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta = {}
    for line in parts[1].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip()
    return meta, parts[2]


def _items(line: str) -> str:
    stripped = line.strip()
    bullet = re.match(r"^[-*]\s+(.*)$", stripped)
    if bullet:
        return bullet.group(1).strip()
    numbered = re.match(r"^\d+\.\s+(.*)$", stripped)
    if numbered:
        return numbered.group(1).strip()
    return ""


def _parse_skill(path: Path) -> dict:
    meta, body = _split_frontmatter(path.read_text(encoding="utf-8"))
    description: list[str] = []
    buckets = {"inputs": [], "outputs": [], "rules": []}
    section = None
    seen_title = False
    for raw in body.splitlines():
        line = raw.strip()
        if line.startswith("# "):
            seen_title = True
            section = None
            continue
        if line.startswith("## "):
            title = re.split(r"[（(]", line[3:].strip(), maxsplit=1)[0].strip()
            section = _SECTION_KEYS.get(title)
            continue
        if not seen_title:
            continue
        if section is None:
            if line and not line.startswith("#"):
                description.append(line)
            elif description:
                section = ""
            continue
        if not section:
            continue
        item = _items(line)
        if item:
            buckets[section].append(item)
    name = meta.get("name") or path.parent.name
    return {
        "name": name,
        "agent": meta.get("agent") or "Coach",
        "version": meta.get("version") or "1.0.0",
        "description": " ".join(description)[:400],
        "inputs": buckets["inputs"],
        "outputs": buckets["outputs"],
        "rules": buckets["rules"],
        "llm_role": LLM_ROLES.get(name, DEFAULT_LLM_ROLE),
    }


def _load_skills() -> list:
    if not SKILLS_DIR.is_dir():
        return []
    skills = []
    for path in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        try:
            skills.append(_parse_skill(path))
        except OSError:
            continue
    return skills


SKILLS = _load_skills()


def list_skills() -> list:
    return SKILLS


def get_skill(name: str):
    for skill in SKILLS:
        if skill["name"] == name:
            return skill
    return None
