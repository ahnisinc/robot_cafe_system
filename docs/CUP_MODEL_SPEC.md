# 컵 분할 모델 규격서 · YOLO11n-seg

팀원 예제 코드: [cup_inference_example.py](cup_inference_example.py) (이 저장소에서는 `cafe_vision/detector.py` 가 같은 일을 한다).

다른 Python 프로젝트에는 학습한 **best.pt**를 복사하면 된다. 아래 예시는 프로젝트 안의 `weights/best.pt`에 두고 실행한다. 추론에는 기존 학습 코드, 데이터셋, data.yaml, ROS 2, RealSense SDK가 필요하지 않다. 신뢰하는 출처에서 받은 체크포인트만 사용한다.

## 1. 모델과 입력

| 항목 | 규격 |
|---|---|
| 모델 | Ultralytics YOLO11n-seg, PyTorch 체크포인트(.pt), task = segment |
| 작업 | 컵 인스턴스 분할. 같은 클래스의 컵도 각각 별도 예측으로 반환 가능 |
| 입력 | OpenCV BGR, NumPy uint8, (H, W, 3), 값 0~255 |
| 수집 영상 | 가로 640 × 세로 480, 배열 shape은 (480, 640, 3) |
| 추론 설정 | v2 기본 imgsz=640. 고정 입력 크기는 아니다. Ultralytics가 리사이즈와 패딩을 처리한다. |
| 추가 입력 | Depth, 카메라 내부 파라미터, 로봇 TF 없음 |
| 출력 | 객체마다 9개 중 하나의 클래스, 결합 신뢰도, 박스, 이진 마스크, 외곽선 |
| 확인 환경 | Python 3.12, ultralytics 8.4.40, PyTorch 2.8.0 CPU. CUDA 환경은 해당 장치에 맞는 PyTorch 사용 |

새 환경에서 설치한다. GPU용 PyTorch가 이미 있다면 그대로 사용한다.

```bash
python -m pip install "ultralytics==8.4.40" "opencv-python==4.14.0.94"
```

## 2. 클래스 ID와 라벨 문자열

| ID | 모델 라벨 | 색상 | 작업대 기준 자세 |
|---:|---|---|---|
| 0 | red_upright | 빨강 | 정상 |
| 1 | red_fallen | 빨강 | 쓰러짐 |
| 2 | red_inverted | 빨강 | 뒤집힘 |
| 3 | green_upright | 초록 | 정상 |
| 4 | green_fallen | 초록 | 쓰러짐 |
| 5 | green_inverted | 초록 | 뒤집힘 |
| 6 | blue_upright | 파랑 | 정상 |
| 7 | blue_fallen | 파랑 | 쓰러짐 |
| 8 | blue_inverted | 파랑 | 뒤집힘 |

upright는 입구가 위, fallen은 옆으로 누운 상태, inverted는 입구가 작업대를 향한 상태다. 이미지에서 위아래로 보이는 방향과 무관하다. 색상과 자세를 조합한 단일 클래스라 신뢰도도 객체당 하나다. 배경에는 별도 클래스 ID가 없다. 재학습한 모델은 실제 체크포인트의 model.names를 우선한다.

## 3. 다른 프로젝트에서 바로 실행할 코드

아래 블록을 한 Python 파일로 저장한다. 모델 생성은 한 번만 하고 카메라 루프나 콜백에서는 detect_cups만 호출한다.

```python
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
```

## 4. Ultralytics 출력 필드와 좌표계

아래는 model.predict가 후처리까지 마친 Results 한 건의 규격이다. N은 해당 프레임에서 검출한 객체 수, K는 객체별 다각형 꼭짓점 수다. 단일 이미지도 결과 리스트가 반환되므로 [0]은 첫 번째 이미지다. 그 이미지 속 컵들은 i로 순회한다.

| 접근식 | 형상 및 형식 | 의미 |
|---|---|---|
| r.orig_shape | (H, W) | 원본 높이, 너비 |
| r.boxes.data | (N, 6) Tensor | 일반 predict 기준 각 행은 x1, y1, x2, y2, confidence, class_id |
| r.boxes.cls | (N,) Tensor | 클래스 ID. int로 변환한 뒤 r.names에서 이름 조회 |
| r.boxes.conf | (N,) Tensor | 결합 클래스 신뢰도 0~1 |
| r.boxes.xyxy | (N, 4) Tensor | 원본 픽셀 단위 좌상단과 우하단 |
| r.masks.data | (N, H, W) Tensor | retina_masks=True 기준. 확인 환경에서 uint8, 값 0 또는 1 |
| r.masks.xy[i] | (K, 2) NumPy 배열 | 원본 픽셀 단위 외곽선 (x, y) |
| r.masks.xyn[i] | (K, 2) NumPy 배열 | 너비·높이로 정규화한 외곽선 (x/W, y/H) |

- 동일한 i의 박스·라벨·마스크가 한 객체에 속한다. i는 프레임 사이에 유지되는 추적 ID가 아니다.
- 640×480 영상에서 두 컵을 검출하면 마스크 텐서는 (2, 480, 640)이고 개별 마스크는 (480, 640)이다. 미검출이면 박스 수가 0이고 r.masks가 None일 수 있다.
- 원점은 좌상단이다. x는 오른쪽, y는 아래로 증가한다. 배열은 mask[y, x]로 접근한다. 정밀한 픽셀 선택에는 이진 마스크를 쓴다.
- conf는 검출 신뢰도 하한, iou는 중복 박스 억제 기준이다. agnostic_nms=True는 같은 컵이 다른 클래스로 중복 검출되는 현상을 줄이지만 실제로 겹친 컵을 누락할 수 있다.
- 이 예시의 mask는 bool이다. uint8 마스크를 그대로 NumPy 인덱스로 사용하면 정수 인덱싱이 되므로 주의한다.

## 5. ROS 2 및 RGB-D 연결

ROS 2에서는 CvBridge의 imgmsg_to_cv2(msg, desired_encoding="bgr8") 결과를 detect_cups에 넘긴다. RGB 순서 NumPy 배열만 있다면 cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)로 한 번 변환한다. 카메라가 bgr8로 제공한 영상은 바로 사용한다.

```python
# bgr과 depth_z16은 같은 프레임이며 Depth가 RGB 픽셀에 정렬되어 있어야 한다.
for cup in detect_cups(bgr):
    valid = cup["mask"] & (depth_z16 > 0)
    v, u = np.nonzero(valid)
    z_m = depth_z16[v, u].astype(np.float32) * depth_scale_m
    print(cup["label"], len(z_m))
```

마스크는 화면에서 보이는 컵 윤곽을 기준으로 학습했다. 내부 구멍이나 배경 픽셀이 섞일 수 있다. 자세는 세 종류의 분류값이며 모델은 3D 좌표, 회전각, 6D Pose, 로봇 기준 파지점을 직접 출력하지 않는다. 3D 점이 필요하면 함께 제공한 cup_model.py의 points_from_depth를 사용한다.

## 확인 범위

클래스 순서는 v2 data.yaml과 같은 구성으로 별도 시험 학습한 체크포인트에서 대조했다. 사용자 PC에서 학습한 가중치는 직접 확인하지 못했으므로 예시 코드가 실행 시 작업 종류와 클래스 순서를 검사한다. v2 기본 학습 크기는 640이고 별도 CPU 시험은 160으로 진행했다.
