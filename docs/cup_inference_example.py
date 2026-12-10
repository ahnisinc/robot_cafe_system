from pathlib import Path
import cv2
import numpy as np
from ultralytics import YOLO

weights = Path(__file__).resolve().parent / "weights" / "best.pt"
model = YOLO(str(weights.resolve(strict=True)))
print("task", model.task)
print("classes", model.names)
print("training imgsz", model.model.args.get("imgsz"))
expected = [f"{c}_{p}" for c in ("red", "green", "blue")
            for p in ("upright", "fallen", "inverted")]
if model.task != "segment" or model.names != dict(enumerate(expected)):
    raise ValueError("컵 v2 모델의 클래스 또는 순서가 다릅니다.")

def detect_cups(bgr):
    if not isinstance(bgr, np.ndarray) or bgr.dtype != np.uint8 or bgr.ndim != 3 or bgr.shape[2] != 3:
        raise ValueError("H×W×3 BGR uint8 영상이 필요합니다.")
    r = model.predict(
        source=bgr, imgsz=640, conf=0.25, iou=0.70,
        retina_masks=True, agnostic_nms=True, verbose=False
    )[0]
    if len(r.boxes) == 0:
        return []
    if r.masks is None or len(r.masks) != len(r.boxes):
        raise RuntimeError("분할 마스크와 박스 개수가 일치하지 않습니다.")
    masks = r.masks.data.cpu().numpy().astype(bool)
    if masks.shape[1:] != bgr.shape[:2]:
        raise RuntimeError("원본과 마스크 해상도가 다릅니다.")
    boxes = r.boxes.cpu()
    polygons = r.masks.xy
    cups = []
    for i, mask in enumerate(masks):
        cid = int(boxes.cls[i].item())
        label = r.names[cid]
        color, pose = label.split("_", 1)
        cups.append({
            "class_id": cid,
            "label": label,
            "color": color,
            "pose": pose,
            "confidence": float(boxes.conf[i].item()),
            "xyxy": boxes.xyxy[i].numpy().copy(),
            "mask": mask,
            "polygon": polygons[i],
        })
    return cups

if __name__ == "__main__":
    frame = cv2.imread("sample.png")
    if frame is None:
        raise FileNotFoundError("실행 폴더에 sample.png를 넣으세요.")
    for i, cup in enumerate(detect_cups(frame)):
        print(i, cup["label"], cup["confidence"], cup["xyxy"], cup["mask"].shape)
        mask255 = cup["mask"].astype(np.uint8) * 255
        cv2.imwrite(f"mask_{i}.png", mask255)
        cv2.imwrite(f"cup_{i}.png", cv2.bitwise_and(frame, frame, mask=mask255))
