"""YOLO seg 모델로 컵 후보(색 + 마스크)를 찾는다. ultralytics 는 이 파일에서만 쓴다."""

import cv2
import numpy as np

COLORS = ("yellow", "blue", "red")


class YoloCupDetector:

    def __init__(self, model_path):

        from ultralytics import YOLO

        self.model = YOLO(model_path)

    def detect(self, color_bgr):
        """컬러 영상 → 후보 목록 [{color, conf, mask(영상 크기 bool)}]."""

        result = self.model(color_bgr, verbose=False)[0]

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
