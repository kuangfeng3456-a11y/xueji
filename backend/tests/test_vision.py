"""YOLO 视觉复核测试（app/services/vision.py + app/api/focus.py 的 /vision 接口）。

覆盖：模型缺失/依赖缺失的降级、后处理解码与 NMS、在场判定与分心物提示、
接口落库（见证数/离开次数/连续离开中止）、检测不可用时不落库。
"""

import io

import numpy as np
import pytest
from PIL import Image

from app.api import focus as focus_api
from app.config import settings
from app.models import FocusSession, Violation
from app.services import vision


def _frame(width=64, height=48, color=(30, 40, 50)) -> bytes:
    """构造一张合法的小图，避免依赖历史上那张有损的 1×1 PNG fixture。"""
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


FRAME = _frame()

PERSON = vision.PERSON_ID
PHONE = vision.COCO_NAMES.index("cell phone")
BOOK = vision.COCO_NAMES.index("book")


def _fresh(monkeypatch, **overrides):
    """构造一个不受全局单例状态影响的检测器，并覆盖 YOLO_* 配置。"""
    for key, value in overrides.items():
        monkeypatch.setattr(settings, key, value)
    return vision.YoloDetector()


# ------------------------------------------------------------------ 降级分支


def test_detector_reports_not_configured_when_model_missing(monkeypatch):
    detector = _fresh(monkeypatch, YOLO_MODEL_PATH="D:/90/backend/models/not-exists.onnx")

    capability = detector.capability()
    assert capability["status"] == vision.NOT_CONFIGURED
    assert capability["model_exists"] is False
    assert "not-exists.onnx" in capability["detail"]

    result = detector.detect(FRAME)
    assert result["status"] == vision.NOT_CONFIGURED
    # 降级时 present 必须是 None，调用方不能把"没判断出来"当成"不在场"
    assert detector.inspect_presence(FRAME)["present"] is None


def test_detector_reports_not_configured_when_disabled(monkeypatch):
    detector = _fresh(monkeypatch, YOLO_ENABLED=False)
    assert detector.capability()["status"] == vision.NOT_CONFIGURED
    assert "YOLO_ENABLED=false" in detector.capability()["detail"]


def test_detector_reports_sdk_missing_without_onnxruntime(monkeypatch):
    monkeypatch.setenv("YOLO_ENABLED", "true")
    import sys

    monkeypatch.setitem(sys.modules, "onnxruntime", None)
    monkeypatch.setitem(sys.modules, "ultralytics", None)
    detector = _fresh(monkeypatch)

    capability = detector.capability()
    assert capability["status"] == vision.SDK_MISSING
    assert "pip install onnxruntime" in capability["detail"]


# ------------------------------------------------------------------ 后处理


def _raw(rows):
    """按 YOLOv8 契约 (1, 4+C, N) 构造输出。"""
    count = len(vision.COCO_NAMES)
    data = np.zeros((1, 4 + count, len(rows)), dtype=np.float32)
    for index, (cx, cy, w, h, cls, conf) in enumerate(rows):
        data[0, 0, index] = cx
        data[0, 1, index] = cy
        data[0, 2, index] = w
        data[0, 3, index] = h
        data[0, 4 + cls, index] = conf
    return data


def test_decode_restores_boxes_and_nms_suppresses_overlap():
    raw = _raw([
        (320, 320, 200, 400, PERSON, 0.9),   # 同一个人被预测两次
        (325, 322, 210, 405, PERSON, 0.75),
        (120, 560, 60, 40, PHONE, 0.6),
    ])

    objects = vision._decode(
        raw, scale=1.0, pad_x=0, pad_y=0, orig_w=640, orig_h=640,
        conf_thres=0.25, iou_thres=0.45,
    )

    assert len(objects) == 2, "同一目标的重叠框必须被 NMS 抑制"
    assert objects[0]["label"] == "person"
    assert objects[0]["conf"] == 0.9
    assert objects[1]["label_zh"] == "手机"
    # 中心点坐标已还原到原图（这里原图就是 640×640）
    assert objects[0]["box"][0] == pytest.approx(320, abs=1)
    assert objects[0]["box"][1] == pytest.approx(320, abs=1)


def test_decode_ignores_boxes_below_confidence():
    raw = _raw([(320, 320, 200, 400, PERSON, 0.12)])
    assert vision._decode(raw, 1.0, 0, 0, 640, 640, conf_thres=0.25, iou_thres=0.45) == []


def test_decode_applies_letterbox_padding_back():
    # 640 输入、上下各 80 padding（原始图更宽），框中心应在还原后落在图中央
    raw = _raw([(320, 320, 200, 400, PERSON, 0.9)])
    objects = vision._decode(raw, 1.0, 0, 80, 640, 480, conf_thres=0.25, iou_thres=0.45)
    assert objects and objects[0]["box"][1] == pytest.approx(240, abs=2)


def test_decode_supports_yolov5_objectness_shape():
    count = len(vision.COCO_NAMES)
    data = np.zeros((1, 5 + count, 1), dtype=np.float32)
    data[0, :4, 0] = [320, 320, 200, 400]
    data[0, 4, 0] = 0.8   # objectness
    data[0, 5 + PERSON, 0] = 0.9
    objects = vision._decode(data, 1.0, 0, 0, 640, 640, 0.25, 0.6)
    assert objects[0]["conf"] == pytest.approx(0.72, abs=0.01)


# ------------------------------------------------------------------ 在场判定


def _fake_detect(objects, size=(640, 480)):
    def _detect(image_bytes, conf=None, iou=None):
        return {
            "status": vision.OK,
            "detail": "stub",
            "image_size": list(size),
            "objects": objects,
            "latency_ms": 1.0,
            "backend": "stub",
        }
    return _detect


def test_inspect_presence_marks_seated_person(monkeypatch):
    detector = _fresh(monkeypatch)
    person_box = {
        "class_id": PERSON, "label": "person", "label_zh": "人", "conf": 0.8,
        "box": [240, 200, 240, 300], "area": 240 * 300,
    }
    monkeypatch.setattr(detector, "detect", _fake_detect([person_box]))

    result = detector.inspect_presence(FRAME)
    assert result["present"] is True
    assert result["persons"] == 1
    assert "座位上" in result["note"]


def test_inspect_presence_rejects_tiny_person_box(monkeypatch):
    detector = _fresh(monkeypatch, YOLO_PERSON_MIN_AREA=0.1)
    tiny = {
        "class_id": PERSON, "label": "person", "label_zh": "人", "conf": 0.6,
        "box": [10, 10, 40, 40], "area": 1600,   # 640×480 的 0.5%
    }
    monkeypatch.setattr(detector, "detect", _fake_detect([tiny]))

    result = detector.inspect_presence(FRAME)
    assert result["present"] is False
    assert result["persons"] == 0


def test_inspect_presence_reports_distraction(monkeypatch):
    detector = _fresh(monkeypatch)
    person = {
        "class_id": PERSON, "label": "person", "label_zh": "人", "conf": 0.8,
        "box": [240, 200, 240, 300], "area": 72000,
    }
    phone = {
        "class_id": PHONE, "label": "cell phone", "label_zh": "手机", "conf": 0.6,
        "box": [100, 400, 60, 40], "area": 2400,
    }
    book = {
        "class_id": BOOK, "label": "book", "label_zh": "书本", "conf": 0.2,  # 低于提示阈值
        "box": [400, 400, 60, 40], "area": 2400,
    }
    monkeypatch.setattr(detector, "detect", _fake_detect([person, phone, book]))

    result = detector.inspect_presence(FRAME)
    assert [item["label"] for item in result["distractions"]] == ["手机"]
    assert result["note"].endswith("手机")


def test_inspect_presence_uses_real_model_when_available():
    """模型存在时跑一次真推理，确保 ONNX 前后处理没有被改坏。"""
    if not vision.detector.model_path.exists():
        pytest.skip("本机没有 yolo 模型文件")
    result = vision.detector.detect(FRAME)
    assert result["status"] == vision.OK, result["detail"]
    assert "objects" in result


# ------------------------------------------------------------------ 接口


def _start(api, token, goal_id):
    response = api(
        "POST", "/api/focus/start", token=token,
        json={"goal_id": goal_id, "planned_minutes": 5},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _vision(api, token, session_id, record=True):
    return api(
        "POST", f"/api/focus/{session_id}/vision", token=token,
        params={"record": str(record).lower()},
        files={"file": ("frame.jpg", FRAME, "image/jpeg")},
    )


def test_vision_status_reports_capability(api, auth):
    body = api("GET", "/api/focus/vision/status", token=auth["token"])
    assert body.status_code == 200, body.text
    payload = body.json()
    assert payload["available"] is True
    assert payload["status"] == vision.OK
    assert payload["model_path"].endswith(".onnx")


def test_vision_endpoint_records_presence(api, auth, goal, monkeypatch):
    session = _start(api, auth["token"], goal["id"])
    present_result = {
        "status": vision.OK, "detail": "stub", "present": True, "persons": 1,
        "person_conf": 0.8, "objects": [], "distractions": [], "note": "YOLO 已确认你在座位上",
        "latency_ms": 3.0, "backend": "stub",
    }
    monkeypatch.setattr(focus_api.vision.detector, "inspect_presence", lambda _: present_result)

    body = _vision(api, auth["token"], session["id"])
    assert body.status_code == 200, body.text
    payload = body.json()
    assert payload["recorded"] is True
    assert payload["present"] is True
    assert payload["snapshots"] == 1
    assert payload["leaves"] == 0
    assert payload["aborted"] is False


def test_vision_endpoint_aborts_after_three_absences(api, auth, goal, db, monkeypatch):
    session = _start(api, auth["token"], goal["id"])
    absent = {
        "status": vision.OK, "detail": "stub", "present": False, "persons": 0,
        "person_conf": 0.0, "objects": [], "distractions": [], "note": "YOLO 未检测到在座的人",
        "latency_ms": 3.0, "backend": "stub",
    }
    monkeypatch.setattr(focus_api.vision.detector, "inspect_presence", lambda _: absent)

    for _ in range(3):
        body = _vision(api, auth["token"], session["id"]).json()
    assert body["leaves"] == 3
    assert body["aborted"] is True

    stored = db.get(FocusSession, session["id"])
    assert stored.status == "aborted"
    kinds = [row.kind for row in db.query(Violation).all()]
    assert kinds == ["vision_leave"]


def test_vision_endpoint_skips_recording_when_detector_unavailable(api, auth, goal, monkeypatch):
    session = _start(api, auth["token"], goal["id"])
    degraded = {
        "status": vision.NOT_CONFIGURED, "detail": "未找到模型文件", "present": None,
        "persons": 0, "distractions": [], "objects": [], "note": "视觉复核不可用",
    }
    monkeypatch.setattr(focus_api.vision.detector, "inspect_presence", lambda _: degraded)

    payload = _vision(api, auth["token"], session["id"]).json()
    assert payload["available"] is False
    assert payload["recorded"] is False
    assert payload["present"] is None
    assert payload["snapshots"] == 0, "检测不可用时不得累加见证数"


def test_vision_endpoint_rejects_non_image(api, auth, goal):
    session = _start(api, auth["token"], goal["id"])
    body = api(
        "POST", f"/api/focus/{session['id']}/vision", token=auth["token"],
        files={"file": ("frame.png", b"not-an-image", "image/png")},
    )
    assert body.status_code == 400
    assert "不匹配" in body.json()["detail"]



