from app.services import quiz_align


def _reading_item(**kwargs):
    base = {
        "format": "choice",
        "question": "What is the main idea of the passage?",
        "options": [
            "Remote work brings both benefits and challenges",
            "Only COVID-19 caused office closures",
            "Hybrid models have no drawbacks",
            "Commute time never matters",
        ],
        "answer_index": 0,
        "material": {
            "kind": "passage",
            "content": (
                "Remote work became common after COVID-19. Employees gain flexibility "
                "and better work-life balance, but isolation and communication issues "
                "remain challenges. Many companies now prefer hybrid models that mix "
                "home and office days. Benefits and challenges both shape the future "
                "of remote work across industries worldwide today."
            )
            + (" word" * 40),
        },
    }
    base.update(kwargs)
    return base


def test_reading_rejects_open_answer():
    item = _reading_item(format="writing", options=[])
    assert "开放作答" in quiz_align.alignment_issue("仔细阅读", item)


def test_reading_rejects_missing_options():
    item = _reading_item(options=["only one"])
    assert "4 个选项" in quiz_align.alignment_issue("仔细阅读", item)


def test_reading_accepts_grounded_mcq():
    assert quiz_align.alignment_issue("仔细阅读", _reading_item()) == ""


def test_reading_subtypes():
    assert quiz_align.kind_of("选词填空") == "cloze"
    assert quiz_align.kind_of("长篇阅读") == "matching"
    assert quiz_align.kind_of("仔细阅读") == "careful"
    assert quiz_align.kind_of("短对话") == "listening"
    assert quiz_align.kind_of("议论文结构") == "writing"
    assert quiz_align.kind_of("中国文化") == "translation"
