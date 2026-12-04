from app.services import quiz_align, translation_quiz


class _Point:
    def __init__(self, name="翻译", kp_id=1):
        self.id = kp_id
        self.name = name


def test_translation_rejects_mcq():
    item = {
        "format": "choice",
        "question": "Translate the following Chinese sentence into English:\n他每天坐地铁上班。",
        "options": ["A", "B", "C", "D"],
        "source_text": "他每天坐地铁上班。",
    }
    assert "选择题" in quiz_align.alignment_issue("翻译", item)


def test_translation_open_prompt_passes():
    items = translation_quiz.build_translation_questions([_Point()], 2)
    assert len(items) == 2
    for item in items:
        assert item["format"] == "translation"
        assert item["options"] == []
        assert item["source_text"]
        assert not quiz_align.alignment_issue("翻译", item)


def test_kind_of_translation_points():
    assert quiz_align.kind_of("翻译") == "translation"
    assert quiz_align.kind_of("翻译-句子结构") == "translation"
    assert quiz_align.kind_of("中国文化") == "translation"
