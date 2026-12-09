"""YOLO11n-seg 로 컵 후보(색 + 자세 + 마스크)를 찾는다. ultralytics 는 이 파일에서만 쓴다.

모델 규격: 클래스 9개 = 색(red, green, blue) × 자세(upright, fallen, inverted), 학습 영상 640×480.
fallen 은 이 프로젝트의 lying 과 같다.
"""

import numpy as np

COLORS = ("red", "green", "blue")
MODEL_POSES = ("upright", "fallen", "inverted")
CLASS_NAMES = tuple(f"{color}_{pose}" for color in COLORS for pose in MODEL_POSES)
POSE_NAMES = {"upright": "upright", "fallen": "lying", "inverted": "inverted"}

PREDICT_ARGS = {
    "imgsz": 640,
    "conf": 0.25,
    "iou": 0.70,
    "retina_masks": True,
    "agnostic_nms": True,
    "verbose": False,
}


def check_model(model):
    """seg 모델이고 클래스가 CLASS_NAMES 순서와 같아야 한다 (다른 모델이면 시작할 때 거른다)."""

    names = tuple(model.names[i] for i in sorted(model.names))
    if model.task != "segment" or names != CLASS_NAMES:
        raise RuntimeError(
            f"cup 모델은 seg 이고 클래스가 {CLASS_NAMES} 여야 합니다 "
            f"(지금: task={model.task}, names={names}). cafe_vision/README.md 3절 참고"
        )


class YoloCupDetector:

    def __init__(self, model_path):

        from ultralytics import YOLO

        self.model = YOLO(model_path)
        check_model(self.model)

    def detect(self, color_bgr):
        """컬러 영상(BGR uint8) → 후보 목록 [{color, pose, conf, mask(영상 크기 bool)}]."""

        result = self.model(color_bgr, **PREDICT_ARGS)[0]

        if result.boxes is None or result.masks is None:
            return []

        classes = result.boxes.cls.cpu().numpy().astype(int)
        confs = result.boxes.conf.cpu().numpy()
        masks = result.masks.data.cpu().numpy().astype(bool)

        if masks.shape[1:] != color_bgr.shape[:2]:
            raise RuntimeError(f"마스크 해상도 {masks.shape[1:]} 가 영상 {color_bgr.shape[:2]} 와 다릅니다")

        candidates = []
        for cls, conf, mask in zip(classes, confs, masks):
            color, pose = CLASS_NAMES[cls].split("_")
            candidates.append({"color": color, "pose": POSE_NAMES[pose], "conf": float(conf), "mask": mask})

        return candidates
