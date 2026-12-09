"""YOLO seg 모델로 컵 후보(색 + 마스크)를 찾는다. ultralytics 는 이 파일에서만 쓴다."""

import cv2
import numpy as np

COLORS = ("yellow", "blue", "red")


def check_model(model):
    """seg 모델이고 클래스가 COLORS 순서와 같아야 한다 (예전 pose 모델 등을 시작할 때 거른다)."""

    names = tuple(model.names[i] for i in sorted(model.names))
    if model.task != "segment" or names != COLORS:
        raise RuntimeError(
            f"cup 모델은 seg 이고 클래스가 {COLORS} 여야 합니다 (지금: task={model.task}, names={names}). "
            "cafe_vision/README.md 3절대로 다시 학습하세요"
        )


class YoloCupDetector:

    def __init__(self, model_path):

        from ultralytics import YOLO

        self.model = YOLO(model_path)
        check_model(self.model)

    def detect(self, color_bgr):
        """컬러 영상 → 후보 목록 [{color, conf, mask(영상 크기 bool)}]."""

        # 한 컵이 두 색으로 남지 않도록 색(클래스)과 상관없이 겹침 제거
        result = self.model(color_bgr, verbose=False, agnostic_nms=True)[0]

        if result.boxes is None or result.masks is None:
            return []

        classes = result.boxes.cls.cpu().numpy().astype(int)
        confs = result.boxes.conf.cpu().numpy()
        candidates = []

        for cls, conf, polygon in zip(classes, confs, result.masks.xy):
            mask = np.zeros(color_bgr.shape[:2], np.uint8)
            if len(polygon):
                cv2.fillPoly(mask, [np.round(polygon).astype(np.int32)], 1)
            candidates.append({"color": COLORS[cls], "conf": float(conf), "mask": mask.astype(bool)})

        return candidates
