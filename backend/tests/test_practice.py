import json
from datetime import date, timedelta

from sqlalchemy import select

from app.models import CustomPracticeEntry, KnowledgePoint, PracticeDailyItem, PracticeMark
from app.services import practice as practice_service
from app.services.flashcards import review_card


def _point(db, goal, name, weight=1.0):
    point = KnowledgePoint(goal_id=goal.id, name=name, weight=weight)
    db.add(point)
    db.commit()
    return point


def test_daily_unique_counts_only_first_independent_correct(db, db_user_goal):
    user, goal = db_user_goal
    point = _point(db, goal, "路由与交换")

    first = practice_service.record_attempt(
        db, user, goal, "kp", str(point.id), correct=True, mode="recall", kp_id=point.id
    )
    second = practice_service.record_attempt(
        db, user, goal, "kp", str(point.id), correct=True, mode="recall", kp_id=point.id
    )
    assert first["newly_counted"] is True
    assert first["daily"]["completed"] == 1
    assert second["newly_counted"] is False
    assert second["daily"]["completed"] == 1


def test_wrong_and_prompt_do_not_increase_daily_count(db, db_user_goal):
    user, goal = db_user_goal
    point = _point(db, goal, "OSPFv3")

    missed = practice_service.record_attempt(
        db, user, goal, "kp", str(point.id), correct=False, mode="recall", kp_id=point.id
    )
    prompted = practice_service.record_attempt(
        db, user, goal, "kp", str(point.id), correct=True, mode="prompt", kp_id=point.id
    )
    assert missed["newly_counted"] is False
    assert prompted["newly_counted"] is False
    assert prompted["daily"]["completed"] == 0
    assert prompted["ever_missed"] is True


def test_later_correct_keeps_ever_missed_and_star_filter(db, db_user_goal):
    user, goal = db_user_goal
    point = _point(db, goal, "VLAN")
    practice_service.record_attempt(
        db, user, goal, "kp", str(point.id), correct=False, mode="recall", kp_id=point.id
    )
    practice_service.record_attempt(
        db, user, goal, "kp", str(point.id), correct=True, mode="recall", kp_id=point.id
    )
    mark = db.scalar(select(PracticeMark))
    assert mark.ever_missed is True
    assert mark.miss_count == 1
    assert mark.last_result == "correct"

    practice_service.set_star(db, user, goal, "kp", str(point.id), True, kp_id=point.id)
    session = practice_service.start_session(
        db, user, goal, round_size=5, mode="recall", filter_key="missed", item_types=["kp"]
    )
    keys = [item["item_key"] for item in session["items"]]
    assert f"kp:{point.id}" in keys
    starred = practice_service.start_session(
        db, user, goal, round_size=5, mode="recall", filter_key="starred", item_types=["kp"]
    )
    assert starred["items"][0]["item_key"] == f"kp:{point.id}"
    assert starred["items"][0]["starred"] is True


def test_round_size_and_end_of_round_recap(db, db_user_goal):
    user, goal = db_user_goal
    points = [_point(db, goal, name) for name in ("A", "B", "C", "D", "E", "F")]
    started = practice_service.start_session(
        db, user, goal, round_size=5, mode="recall", filter_key="all", item_types=["kp"]
    )
    assert started["total"] == 5
    first = started["items"][0]
    practice_service.answer_session_item(
        db, user, goal, started["session_id"], first["item_key"], remembered=True
    )
    recap = practice_service.finish_session(db, user, goal, started["session_id"])
    assert recap["answered"] == 1
    assert recap["skipped"] == 4
    assert len(recap["items"]) == 5
    assert recap["correct"] == 1
    titles = {item["title"] for item in recap["items"]}
    assert first["title"] in titles
    assert recap["daily"]["completed"] == 1
    assert len(points) == 6


def test_choice_and_spell_modes(db, db_user_goal):
    user, goal = db_user_goal
    practice_service.import_entries(
        db,
        user,
        goal,
        "terms.json",
        json.dumps(
            [
                {"term": "ACL", "meaning": "访问控制列表"},
                {"term": "NAT", "meaning": "网络地址转换"},
                {"term": "STP", "meaning": "生成树协议"},
                {"term": "VLAN", "meaning": "虚拟局域网"},
            ]
        ).encode("utf-8"),
        source_name="实验术语",
    )
    choice = practice_service.start_session(
        db, user, goal, round_size=5, mode="choice_meaning", filter_key="all", item_types=["custom"]
    )
    item = choice["items"][0]
    assert item["options"] and item["correct_key"]
    wrong_key = next(opt["key"] for opt in item["options"] if opt["key"] != item["correct_key"])
    wrong = practice_service.answer_session_item(
        db, user, goal, choice["session_id"], item["item_key"], chosen_key=wrong_key
    )
    assert wrong["correct"] is False
    assert wrong["newly_counted"] is False

    spell = practice_service.start_session(
        db, user, goal, round_size=5, mode="spell", filter_key="all", item_types=["custom"]
    )
    target = spell["items"][0]
    typo = practice_service.answer_session_item(
        db, user, goal, spell["session_id"], target["item_key"], typed="zzz"
    )
    assert typo["correct"] is False
    ok = practice_service.answer_session_item(
        db,
        user,
        goal,
        spell["session_id"],
        target["item_key"],
        typed="  " + target["spell_answer"].upper() + " ",
    )
    assert ok["correct"] is True
    assert ok["newly_counted"] is True


def test_import_txt_csv_json_and_reject_invalid(db, db_user_goal):
    user, goal = db_user_goal
    txt = practice_service.import_entries(
        db, user, goal, "a.txt", "OSPFv2\t开放最短路径优先\nBGP|边界网关协议\n".encode("utf-8")
    )
    assert txt["created"] == 2
    csv_body = "term,meaning,example\nQoS,服务质量,带宽保障\nOSPFv2,开放最短路径优先,重复应跳过\n".encode("utf-8")
    csv_result = practice_service.import_entries(db, user, goal, "b.csv", csv_body)
    assert csv_result["created"] == 1
    assert csv_result["skipped"] == 1
    assert csv_result["total"] == 3
    try:
        practice_service.import_entries(db, user, goal, "bad.txt", "只有一行没有释义".encode("utf-8"))
        assert False, "should have failed"
    except ValueError as exc:
        assert "有效条目" in str(exc)
    try:
        practice_service.import_entries(db, user, goal, "bad.txt", b"\xff\xfe\x80\x81term,meaning")
        assert False, "should have failed"
    except ValueError as exc:
        assert "UTF-8" in str(exc)

    rows = db.scalars(select(CustomPracticeEntry)).all()
    terms = {row.term for row in rows}
    assert terms == {"OSPFv2", "BGP", "QoS"}


def test_legacy_flashcard_review_still_uses_old_schedule(db, db_user_goal):
    user, goal = db_user_goal
    point = _point(db, goal, "听力")
    today = date.today()
    result = review_card(db, user.id, goal.id, point.id, True)
    assert result["mastery"] == 0.08
    assert result["stage"] == 1
    assert result["next_review_at"] == today + timedelta(days=2)
    # 传统翻面评分按提示处理，不计入当日独立完成
    progress = practice_service.daily_progress(db, user.id, goal.id, today)
    assert progress["completed"] == 0


def test_practice_api_round_and_daily_review_payload(api, auth, goal, imported_points):
    token = auth["token"]
    goal_id = goal["id"]
    started = api(
        "POST",
        f"/api/goals/{goal_id}/practice/start",
        token=token,
        json={"round_size": 5, "mode": "recall", "filter": "all", "item_types": ["kp"]},
    )
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["total"] <= 5
    item = body["items"][0]
    answered = api(
        "POST",
        f"/api/goals/{goal_id}/practice/sessions/{body['session_id']}/answer",
        token=token,
        json={"item_key": item["item_key"], "remembered": True},
    )
    assert answered.status_code == 200, answered.text
    assert answered.json()["newly_counted"] is True
    finished = api(
        "POST",
        f"/api/goals/{goal_id}/practice/sessions/{body['session_id']}/finish",
        token=token,
    )
    assert finished.status_code == 200, finished.text
    recap = finished.json()
    assert recap["answered"] == 1
    assert len(recap["items"]) == body["total"]

    dash = api("GET", "/api/dashboard", token=token)
    assert dash.status_code == 200, dash.text
    practice_today = dash.json()["practice_today"]
    assert practice_today["completed"] == 1
    assert practice_today["target"] == 20

    review = api(
        "PUT",
        f"/api/goals/{goal_id}/daily-review",
        token=token,
        json={"energy": 3, "next_pace": "same", "hard_note": ""},
    )
    assert review.status_code == 200, review.text
    assert review.json()["practice_completed"] == 1
    assert review.json()["practice_target"] == 20


def test_practice_start_rejects_invalid_round_size(api, auth, goal):
    resp = api(
        "POST",
        f"/api/goals/{goal['id']}/practice/start",
        token=auth["token"],
        json={"round_size": 7, "mode": "recall"},
    )
    assert resp.status_code == 400
