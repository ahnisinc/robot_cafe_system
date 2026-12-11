"""YOLO11n-seg 로 컵 후보(색 + 자세 + 마스크)를 찾는다. ultralytics 는 이 파일에서만 쓴다.

모델 규격: 클래스 9개 = 색(red, green, blue) × 자세(upright, fallen, inverted), 학습 영상 640×480.
fallen 은 이 프로젝트의 lying 과 같다.
색상은 마스크 안 유채색 픽셀의 HSV Hue(원형 평균)로 보정해 조명/민트색 오분류를 줄인다.
"""

import cv2
import numpy as np

COLORS = ("red", "green", "blue")
MODEL_POSES = ("upright", "fallen", "inverted")
CLASS_NAMES = tuple(f"{color}_{pose}" for color in COLORS for pose in MODEL_POSES)
POSE_NAMES = {"upright": "upright", "fallen": "lying", "inverted": "inverted"}

MIN_COLORED_PIXELS = 50
MIN_SATURATION = 40
MIN_VALUE = 40
HUE_GREEN_MIN = 25.0
HUE_BLUE_MIN = 95.0
HUE_RED_WRAP_MIN = 150.0

PREDICT_ARGS = {
    "imgsz": 640,
    "conf": 0.25,
    "iou": 0.70,
    "retina_masks": True,
    "agnostic_nms": True,
    "verbose": False,
}


def classify_color_hsv(color_bgr, mask):
    """마스크 안 유채색 픽셀의 HSV Hue(원형 평균)로 컵 색(red/green/blue)을 판정한다.

    유채색 픽셀이 부족하면 None 을 돌려줘 호출자가 모델 예측 색을 그대로 쓰게 한다.
    실측 기준(OpenCV H 0~179): red≈178(0 부근), green≈63(누운 민트 83), blue≈107.
    """

    pixels = color_bgr[mask]
    if len(pixels) == 0:
        return None

    hsv = cv2.cvtColor(pixels.reshape(-1, 1, 3), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    valid = (hsv[:, 1] >= MIN_SATURATION) & (hsv[:, 2] >= MIN_VALUE)
    if int(valid.sum()) < MIN_COLORED_PIXELS:
        return None

    angles = hsv[valid, 0].astype(np.float64) * (2.0 * np.pi / 180.0)
    hue = (np.degrees(np.arctan2(np.sin(angles).mean(), np.cos(angles).mean())) % 360.0) / 2.0

    if HUE_GREEN_MIN <= hue < HUE_BLUE_MIN:
        return "green"
    if HUE_BLUE_MIN <= hue < HUE_RED_WRAP_MIN:
        return "blue"
    return "red"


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
            model_color, pose = CLASS_NAMES[cls].split("_")
            color = classify_color_hsv(color_bgr, mask) or model_color
            candidates.append({"color": color, "pose": POSE_NAMES[pose], "conf": float(conf), "mask": mask})

        return candidates
