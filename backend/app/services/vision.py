"""YOLO 目标检测：给「强制学习 · 摄像头在场判断」做视觉复核。

设计原则沿用 cloud_services.py（务必保持一致）：

1. **缺模型不崩**：没放 ``models/yolov8n.onnx`` 时导入本模块不会报错，
   调用返回 ``status="not_configured"``，调用方自动退回端侧亮度判断。
2. **缺依赖不崩**：onnxruntime / numpy / Pillow 全部延迟 import 并保护
   ``ImportError``；未安装时返回 ``status="sdk_missing"`` 并给出安装命令。
3. **失败如实上报**：推理出错返回 ``status="error"`` 与截断后的错误摘要，
   绝不编造"检测到 1 人"这类假结果。
4. **不落盘**：``detect()`` / ``inspect_presence()`` 只在内存里解码推理，
   不写任何文件。是否保存原图由接口层决定（默认不保存），原图默认不出浏览器。

模型契约：YOLOv8/v5 ONNX，输入 ``images`` = ``[1, 3, S, S]``，输出
``output0`` = ``[1, 4+C, N]``（无 objectness）或 ``[1, 5+C, N]``（带 objectness），
坐标是 letterbox 后的输入像素。后处理自行做 letterbox 还原 + NMS。
"""

import io
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from ..config import settings

# 与 cloud_services.py 同义的状态常量，前端按同一套四态渲染
OK = "ok"
NOT_CONFIGURED = "not_configured"
SDK_MISSING = "sdk_missing"
ERROR = "error"

# COCO 80 类（YOLOv8 预训练权重自带顺序，不要改）
COCO_NAMES = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush",
]

LABEL_ZH = {
    "person": "人",
    "cell phone": "手机",
    "book": "书本",
    "laptop": "笔记本电脑",
    "tv": "屏幕",
    "keyboard": "键盘",
    "mouse": "鼠标",
    "chair": "椅子",
    "cup": "杯子",
    "bottle": "水瓶",
    "remote": "遥控器",
    "scissors": "剪刀",
    "dining table": "书桌",
    "teddy bear": "玩偶",
}

PERSON_ID = COCO_NAMES.index("person")  # 0
# 专注场景里值得提示的"分心物"，只取少数几类，避免输出噪音
DISTRACTION_IDS = {
    COCO_NAMES.index("cell phone"): "手机",
    COCO_NAMES.index("book"): "书本",
    COCO_NAMES.index("tv"): "屏幕",
    COCO_NAMES.index("teddy bear"): "玩偶",
}

def _label_zh(name: str) -> str:
    return LABEL_ZH.get(name, name)


def _safe_error(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {str(exc)[:160]}"


def _result(status: str, detail: str, **extra) -> Dict:
    payload = {
        "status": status,
        "detail": (detail or "")[:200],
        "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    payload.update(extra)
    return payload


def _letterbox(image: "np.ndarray", size: int) -> Tuple["np.ndarray", float, float, float]:
    """等比缩放 + 灰底填充到 size×size（HWC uint8），返回 blob、缩放比与左/上填充量。"""
    from PIL import Image

    height, width = image.shape[:2]
    scale = min(size / width, size / height)
    new_w, new_h = max(int(round(width * scale)), 1), max(int(round(height * scale)), 1)
    resized = np.asarray(Image.fromarray(image).resize((new_w, new_h)))
    canvas = np.full((size, size, 3), 114, dtype=np.uint8)
    pad_x = (size - new_w) / 2
    pad_y = (size - new_h) / 2
    top, left = int(round(pad_y - 0.1)), int(round(pad_x - 0.1))
    canvas[top:top + new_h, left:left + new_w] = resized
    return canvas, scale, left, top


def _nms(boxes: "np.ndarray", scores: "np.ndarray", iou_thres: float, limit: int = 50) -> List[int]:
    """纯 numpy NMS，返回保留框的下标（按置信度降序）。"""
    if len(boxes) == 0:
        return []
    x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = np.maximum(x2 - x1, 0) * np.maximum(y2 - y1, 0)
    order = scores.argsort()[::-1]
    keep: List[int] = []
    while order.size > 0 and len(keep) < limit:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(x1[i], x1[rest])
        yy1 = np.maximum(y1[i], y1[rest])
        xx2 = np.minimum(x2[i], x2[rest])
        yy2 = np.minimum(y2[i], y2[rest])
        inter = np.maximum(xx2 - xx1, 0) * np.maximum(yy2 - yy1, 0)
        union = areas[i] + areas[rest] - inter
        iou = np.divide(inter, union, out=np.zeros_like(inter), where=union > 0)
        order = rest[iou <= iou_thres]
    return keep


class YoloDetector:
    """延迟加载的 YOLO 检测器，进程内单例（见模块末尾 ``detector``）。"""

    def __init__(self) -> None:
        self._session = None
        self._ultralytics_model = None
        self._backend = ""
        self._status = ""
        self._detail = ""
        self._loaded_path = ""
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ 加载
    @property
    def model_path(self) -> Path:
        return Path(settings.YOLO_MODEL_PATH)

    def _ensure_loaded(self) -> bool:
        if self._session is not None or self._ultralytics_model is not None:
            return True
        with self._lock:
            if self._session is not None or self._ultralytics_model is not None:
                return True
            if not getattr(settings, "YOLO_ENABLED", True):
                self._status, self._detail = NOT_CONFIGURED, "YOLO_ENABLED=false，视觉复核未启用"
                return False
            path = self.model_path
            if not path.exists():
                self._status = NOT_CONFIGURED
                self._detail = f"未找到模型文件 {path}，视觉复核降级为端侧亮度判断"
                return False
            try:
                import onnxruntime as ort  # noqa: F401
            except ImportError:
                onnxruntime = None
            else:
                try:
                    options = ort.SessionOptions()
                    options.intra_op_num_threads = 1
                    options.inter_op_num_threads = 1
                    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                    self._session = ort.InferenceSession(
                        str(path),
                        sess_options=options,
                        providers=["CPUExecutionProvider"],
                    )
                    self._backend = "onnxruntime"
                    self._status = OK
                    self._detail = f"YOLO 模型已加载（{path.name}）"
                    self._loaded_path = str(path)
                    return True
                except Exception as exc:  # noqa: BLE001  模型损坏/算子不支持
                    self._status = ERROR
                    self._detail = f"ONNX 模型加载失败：{_safe_error(exc)}"
                    return False
            # onnxruntime 未安装时尝试 ultralytics（仅在模型为 .pt 时有意义）
            try:
                from ultralytics import YOLO  # type: ignore
            except ImportError:
                self._status = SDK_MISSING
                self._detail = "未安装 onnxruntime，执行 pip install onnxruntime 启用 YOLO 视觉复核"
                return False
            try:
                self._ultralytics_model = YOLO(str(path))
                self._backend = "ultralytics"
                self._status = OK
                self._detail = f"YOLO 模型已加载（{path.name} · ultralytics）"
                self._loaded_path = str(path)
                return True
            except Exception as exc:  # noqa: BLE001
                self._status = ERROR
                self._detail = f"ultralytics 加载失败：{_safe_error(exc)}"
                return False

    def capability(self) -> Dict:
        """能力探测（不跑推理）：给 /vision/status 与集成状态页用。"""
        if self._status not in (OK,) or not self._loaded_path:
            self._ensure_loaded()
        return {
            "status": self._status or NOT_CONFIGURED,
            "detail": self._detail,
            "backend": self._backend,
            "model_path": str(self.model_path),
            "model_exists": self.model_path.exists(),
            "input_size": int(getattr(settings, "YOLO_INPUT_SIZE", 640)),
            "enabled": bool(getattr(settings, "YOLO_ENABLED", True)),
        }

    # ------------------------------------------------------------------ 推理
    def detect(self, image_bytes: bytes, conf: Optional[float] = None,
               iou: Optional[float] = None) -> Dict:
        """对单张图片做目标检测，返回像素坐标框。

        Args:
            image_bytes: jpg / png / webp 原始字节，只在内存解码。
            conf / iou: 覆盖默认阈值（默认取 settings.YOLO_CONF / YOLO_IOU）。

        Returns:
            dict: ``status`` 四态之一；成功时附 ``objects``、``latency_ms``。
        """
        start = time.perf_counter()
        try:
            from PIL import Image
        except ImportError:
            return _result(SDK_MISSING, "未安装 Pillow，无法解码图片：pip install pillow")

        if not self._ensure_loaded():
            return _result(self._status or NOT_CONFIGURED, self._detail)

        conf_thres = float(conf if conf is not None else getattr(settings, "YOLO_CONF", 0.25))
        iou_thres = float(iou if iou is not None else getattr(settings, "YOLO_IOU", 0.45))
        size = int(getattr(settings, "YOLO_INPUT_SIZE", 640))

        try:
            image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        except Exception as exc:  # noqa: BLE001  损坏图片 / 非法格式
            return _result(ERROR, f"图片解码失败：{_safe_error(exc)}", latency_ms=0)
        orig_w, orig_h = image.size
        pixel_array = np.asarray(image)

        try:
            letterboxed, scale, pad_x, pad_y = _letterbox(pixel_array, size)
            blob = np.ascontiguousarray(
                letterboxed.astype(np.float32).transpose(2, 0, 1)[None] / 255.0
            )
            if self._backend == "onnxruntime":
                raw = self._session.run(None, {self._session.get_inputs()[0].name: blob})[0]
            else:
                results = self._ultralytics_model.predict(
                    source=letterboxed, imgsz=size, conf=conf_thres, iou=iou_thres, verbose=False
                )
                raw = _ultralytics_to_raw(results)
                self._backend = "ultralytics"
            objects = _decode(
                raw, scale, pad_x, pad_y, orig_w, orig_h, conf_thres, iou_thres
            )
        except Exception as exc:  # noqa: BLE001  推理阶段异常
            return _result(ERROR, f"YOLO 推理失败：{_safe_error(exc)}",
                           latency_ms=round((time.perf_counter() - start) * 1000, 1))

        latency = round((time.perf_counter() - start) * 1000, 1)
        return _result(
            OK,
            f"检测到 {len(objects)} 个目标",
            backend=self._backend,
            model=Path(self._loaded_path).name,
            image_size=[orig_w, orig_h],
            objects=objects,
            latency_ms=latency,
        )

    def inspect_presence(self, image_bytes: bytes) -> Dict:
        """在场判断：把检测结果翻译成本模块要的结论。

        Returns:
            dict: ``present`` 是否在座、``persons`` 人数、``distractions`` 分心物、
            ``note`` 给前端展示的中文说明。检测失败时 ``present`` 为 ``None``，
            调用方必须当成"没判断出来"而不是"不在场"。
        """
        result = self.detect(image_bytes)
        if result.get("status") != OK:
            return {**result, "present": None, "persons": 0, "distractions": [], "note": "视觉复核不可用"}

        objects = result.get("objects", [])
        width, height = result.get("image_size", [1, 1])
        frame_area = max(float(width) * float(height), 1.0)
        min_area = float(getattr(settings, "YOLO_PERSON_MIN_AREA", 0.03)) * frame_area
        alert_conf = float(getattr(settings, "YOLO_ALERT_CONF", 0.35))

        persons = [obj for obj in objects if obj["class_id"] == PERSON_ID]
        seated = [obj for obj in persons if obj["area"] >= min_area]
        present = bool(seated)
        person_conf = round(max([obj["conf"] for obj in seated], default=0.0), 3)

        distractions = [
            {"label": DISTRACTION_IDS[obj["class_id"]], "conf": obj["conf"]}
            for obj in objects
            if obj["class_id"] in DISTRACTION_IDS and obj["conf"] >= alert_conf
        ]

        if not present:
            note = "YOLO 未检测到在座的人"
        elif len(seated) >= 2:
            note = f"YOLO 检测到 {len(seated)} 人同框"
        else:
            note = "YOLO 已确认你在座位上"
        if distractions:
            note = f"{note} · 画面里有{distractions[0]['label']}"

        return {
            **result,
            "present": present,
            "persons": len(seated),
            "person_conf": person_conf,
            "distractions": distractions,
            "note": note,
        }


def _ultralytics_to_raw(results) -> "np.ndarray":
    """把 ultralytics 的 Results 拼回与 ONNX 同构的 (1, 4+C, N) 数组，复用同一套后处理。"""
    names = getattr(results[0], "names", {}) or {}
    class_count = max(names.keys(), default=len(COCO_NAMES) - 1) + 1
    columns: List["np.ndarray"] = []
    boxes = results[0].boxes
    if boxes is None or len(boxes) == 0:
        return np.zeros((1, 4 + max(class_count, len(COCO_NAMES)), 0), dtype=np.float32)
    xyxy = boxes.xyxy.cpu().numpy()
    conf = boxes.conf.cpu().numpy()
    cls = boxes.cls.cpu().numpy().astype(int)
    centers = np.stack(
        [(xyxy[:, 0] + xyxy[:, 2]) / 2, (xyxy[:, 1] + xyxy[:, 3]) / 2,
         xyxy[:, 2] - xyxy[:, 0], xyxy[:, 3] - xyxy[:, 1]], axis=1
    )
    scores = np.zeros((len(xyxy), class_count), dtype=np.float32)
    scores[np.arange(len(xyxy)), cls] = conf
    out = np.concatenate([centers, scores], axis=1).T[None]
    return out.astype(np.float32)


def _decode(raw: "np.ndarray", scale: float, pad_x: float, pad_y: float,
            orig_w: int, orig_h: int, conf_thres: float, iou_thres: float,
            limit: int = 30) -> List[Dict]:
    """解析 YOLOv8/v5 输出并还原到原图坐标。"""
    pred = np.asarray(raw, dtype=np.float32)
    if pred.ndim == 3:
        pred = pred[0]
    if pred.ndim != 2:
        return []
    # 统一成 (N, 4+C)：YOLOv8 COCO 是 (84, N)、YOLOv5 是 (85, N)，也可能是已转置的 (N, 84)
    if pred.shape[0] in (5, 6, 84, 85) and pred.shape[1] not in (5, 6, 84, 85):
        pred = pred.T
    elif pred.shape[0] < pred.shape[1] and pred.shape[0] <= 100:
        pred = pred.T
    if pred.shape[1] < 5:
        return []

    has_objectness = pred.shape[1] == 85 or pred.shape[1] == 6
    if has_objectness:
        scores = pred[:, 5:] * pred[:, 4:5]
        class_offset = 5
    else:
        scores = pred[:, 4:]
        class_offset = 4
    if scores.size == 0:
        return []

    conf = scores.max(axis=1)
    class_ids = scores.argmax(axis=1)
    keep_conf = conf >= conf_thres
    if not np.any(keep_conf):
        return []
    boxes_c = pred[keep_conf, :4].astype(np.float32)  # cx, cy, w, h（输入像素）
    conf = conf[keep_conf]
    class_ids = class_ids[keep_conf]

    x1 = (boxes_c[:, 0] - boxes_c[:, 2] / 2 - pad_x) / scale
    y1 = (boxes_c[:, 1] - boxes_c[:, 3] / 2 - pad_y) / scale
    x2 = (boxes_c[:, 0] + boxes_c[:, 2] / 2 - pad_x) / scale
    y2 = (boxes_c[:, 1] + boxes_c[:, 3] / 2 - pad_y) / scale
    x1 = np.clip(x1, 0, orig_w)
    y1 = np.clip(y1, 0, orig_h)
    x2 = np.clip(x2, 0, orig_w)
    y2 = np.clip(y2, 0, orig_h)
    xyxy = np.stack([x1, y1, x2, y2], axis=1)

    # 按类别分别做 NMS，避免不同类别互相压制
    merged: List[Tuple[float, int, Tuple[float, float, float, float]]] = []
    for cls_id in np.unique(class_ids):
        idx = np.where(class_ids == cls_id)[0]
        for i in _nms(xyxy[idx], conf[idx], iou_thres, limit=limit):
            box = xyxy[idx][i]
            merged.append((float(conf[idx][i]), int(cls_id), tuple(float(v) for v in box)))
    merged.sort(key=lambda item: item[0], reverse=True)

    objects: List[Dict] = []
    for conf_value, cls_id, (bx1, by1, bx2, by2) in merged[:limit]:
        cx, cy = (bx1 + bx2) / 2, (by1 + by2) / 2
        width, height = bx2 - bx1, by2 - by1
        name = COCO_NAMES[cls_id] if 0 <= cls_id < len(COCO_NAMES) else f"class_{cls_id}"
        objects.append({
            "class_id": cls_id,
            "label": name,
            "label_zh": _label_zh(name),
            "conf": round(conf_value, 3),
            "box": [round(cx, 1), round(cy, 1), round(width, 1), round(height, 1)],
            "area": round(width * height, 1),
        })
    return objects


detector = YoloDetector()
