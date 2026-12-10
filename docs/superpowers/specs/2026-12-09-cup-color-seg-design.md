# 컵 색 구분 + seg 모델 + 점구름 자세 판정 설계

- 날짜: 2026-12-09
- 크기: 프로젝트 (전체 설계)
- 카메라: `cup_look` 에서 **위에서 내려다본다** (옆에서 보기는 가려짐·집는 점 치우침·더미 라벨링 문제로 제외).
- 대체하는 것: `2026-11-20-cup-vision-design.md` 의 "YOLO pose 3클래스(자세) + 키포인트 2개" 탐지. 점구름으로 집는 점을 구하는 부분(`2026-12-09-cup-point-cloud-design.md`)은 그대로 쓰고 확장한다.

> **2026-12-09 수정 (팀 학습 모델 반영)**: 모델은 팀에서 학습한 YOLO11n-seg, 클래스 9개 = 색(red, green, blue) × 자세(upright, fallen, inverted) (`docs/CUP_MODEL_SPEC.md`).
> 메뉴 ↔ 색은 아메리카노 blue, **라떼 green**, 카푸치노 red. **색·누움 여부는 모델, 바로 섬/뒤집힘은 점구름**이 정한다 (2026-12-10 실물에서 모델이 바로 선 컵을 inverted 로 틀림).
> 누운 컵의 입구 쪽은 여전히 점구름(넓은 쪽)으로 정하며, 모르면 집지 않는다. 카메라 컬러는 학습과 같은 640×480.

## 목적과 이유

메뉴마다 컵 색을 정해 두고, 주문이 들어오면 **그 메뉴 색의 컵을 골라 집는다** (시연에서 "주문 = 컵 색"이 눈에 보이게).
컵이 어떤 자세(바로 섬 / 뒤집힘 / 누움)인지는 모델이 아니라 **컵 영역 점구름의 모양**으로 판정한다. 라벨링이 가벼워지고(외곽선 + 색만), 프로젝트 필수 요건인 Point Cloud 활용이 더 분명해진다.

## 목표

- YOLO **seg** 모델, 클래스 = 컵 색 3개: `0 yellow`, `1 blue`, `2 red`.
- 메뉴 ↔ 색: 아메리카노 `blue`, 라떼 `yellow`, 카푸치노 `red` (레시피 YAML 한 줄, 바꾸기 쉬움).
- 요청한 색의 컵 중 신뢰도가 가장 높은 것 하나의 마스크로 점구름 → 자세·집는 점·(누운 컵) 축과 입구 방향.
- 이후 집기 순서(`plan_pick`, `cup_grasp.yaml`)와 공정은 그대로.

## 하지 않는 것

- 다른 색 컵으로 대신 집기 (요청 색이 없으면 실패).
- HSV 등 규칙 기반 색 판정 (색은 모델이 정한다).
- 키포인트 라벨·모델, 컵 더미 개수 세기, 여러 컵 중 "가장 가까운 것" 같은 선택 규칙 (신뢰도 최고 1개).
- 자세를 학습하는 두 번째 모델.

## 실패로 보는 것 (기술적으로 돌아가도)

- 주문과 다른 색 컵을 집는 것.
- 누운 컵 입구 방향을 확신 못 하는데 추측으로 세우는 것 (거꾸로 세워 커피를 받을 수 없음) → 애매하면 `found=False`.

## 흐름

```
주문(americano) → recipes/americano.yaml  Find Cup 단계: cup_color: blue
  → ProcessExecutor: picker.run(checkpoint, report, color="blue")
  → CupPicker → VisionClient.detect_cup("blue") → /vision/detect_cup (요청 color="blue")
  → vision_node: seg 후보 중 color=="blue" 이고 신뢰도 ≥ 기준인 것 중 최고 1개
  → 마스크 → 점구름 → 자세 판정 → 집는 점, yaw, rim_direction
  → 응답 (state, position, yaw, rim_direction, color …) → plan_pick … (기존과 같음)
```

## 인터페이스 변경

- **`cafe_interfaces/srv/DetectCup.srv`**: 요청에 `string color` (빈 문자열 = 아무 색), 응답에 `string color` 추가. 나머지 응답 필드와 의미는 그대로.
- **레시피** (`coffee_process/config/recipes/*.yaml`): `vision_pick` 단계에 `cup_color: <yellow|blue|red>`.
- **`ProcessExecutor`**: `vision_pick` 이면 `picker.run(checkpoint, report, step.get("cup_color", ""))`.
- **`CupPicker.run(checkpoint, report, color="")`**: `vision.detect_cup(color)` 로 넘김. 보고 문구 `컵 탐지: <color> <state>`. 못 찾으면 `"<color> 컵을 찾지 못했습니다: …"`.
- **`VisionClient.detect_cup(color="")`**: 요청에 color, 응답 FIELDS 에 `color` 추가.
- **mock** (`config/robot/virtual/mock/*.yaml`): `color` 는 선택. 없으면 어떤 요청 색에도 답하고 응답 `color` = 요청 색. 있으면 요청 색과 다를 때 `found=False` ("mock: <color> 컵 없음") — 색 흐름을 시뮬레이터에서 확인하는 용도. 기존 세 mock 파일은 `color` 없이 둬서 모든 메뉴가 시뮬레이터에서 계속 동작한다.

## 비전 (`cafe_vision`)

- **`detector.py`**: `COLORS = ("yellow", "blue", "red")`. seg 결과에서 후보 `[{color, conf, mask}]`, `mask` 는 원본 영상 크기 bool 배열 (`result.masks.xy` 다각형을 영상 크기로 채움). 마스크가 없으면 빈 목록.
- **`training/cup.yaml`**: seg 데이터셋 (`kpt_shape`, `flip_idx` 제거), `names` = 위 3색. 학습: `yolo segment train data=… model=yolov8n-seg.pt`.
- **점구름 (`point_cloud.py`)**: 상자 대신 **마스크**를 받는다.
  - 컵 점: 마스크 안 유효 깊이 → base 점, 테이블 + 5 mm 초과만.
  - 테이블 높이: 마스크를 15 px 넓힌(dilate) 테두리(마스크 제외)의 base z 중앙값. 테두리 유효 픽셀 20개 미만이면 마스크 안 하위 5%.
  - 컵 점 200개 미만(2픽셀 간격) → `found=False` "컵 점구름이 부족합니다".
- **자세 판정** (순수 함수, ROS 없이 테스트):
  1. **누움 = 사다리꼴인가**: 컵 점 x, y 주축 방향으로 양 끝 30% 구간 각각의 폭(부축 방향 5~95 퍼센타일 범위)을 잰다.
     두 폭의 차이가 `LYING_TAPER_MM`(초기 8) 이상이면 `lying`, 넓은 쪽이 입구 (종이컵은 입구 ≈ 80, 바닥 ≈ 55 mm).
     위에서 본 선 컵은 원이라 양 끝 폭이 같다. (길이/폭 비는 누운 컵도 약 1.1 이라 쓰지 않는다.)
  2. 아니면 **바로 섬 vs 뒤집힘 = 가운데가 패였나**: 컵 중심부(맨 윗면 픽셀들의 중심에서 반지름의 40% 이내) 픽셀을 본다.
     - 중심부 유효 깊이 비율이 30% 미만 → 입구 안쪽이 안 잡힌 것 → `upright`.
     - 컵 맨 위 높이(컵 점 z 95 퍼센타일) − 중심부 z 중앙값(테이블 높이 점 포함) > `HOLLOW_MM`(초기 15) → `upright`.
     - 그 외 → `inverted` (막힌 바닥이 가장 높다).
  3. 판정에 쓴 값(양 끝 폭 차이, 패인 깊이, 중심부 유효 비율)을 응답 `message` 에 넣어 로그로 기준값을 맞출 수 있게 한다.
- **집는 점**: 지금과 같음 — x, y = 컵 점 평균, z = 컵 점 z 95 퍼센타일. 누운 컵 yaw/rim_direction 은 주축(입구 쪽 부호)으로 `pick_target` 에 넘긴다 (지금 키포인트 대신).
- 기준값(`LYING_TAPER_MM`, `HOLLOW_MM`)은 한 곳의 상수로 두고, 실물 깊이로 맞춘다 (README 에 맞추는 법).
- RViz 발행(`/vision/cup_cloud`, `/vision/cup_pick`)은 그대로.

## 그대로 두는 것

`plan_pick`, `cup_grasp.yaml`(상태별 자세·오프셋), 빈 그리퍼 감지, 작업 영역 사전 검사, 캘리브레이션, 음성 주문, 백엔드.

## 제약

- `DetectCup.srv` 가 바뀌므로 `cafe_interfaces` 재빌드 필요 (`scripts/build.sh`).
- 기존 테스트 유지. 키포인트 기반 테스트(`test_vision_node_logic.py` 누운 컵, `test_training_config.py`)는 새 방식으로 교체.
- 기준값 세 개는 실물 깊이 없이 정한 초기값 → 실물 시험 1단계(탐지 확인)에서 자세별로 확인·조정해야 한다.

## 고려한 방법

| 방법 | 판단 |
|---|---|
| **A. seg 색 3클래스 + 점구름 모양 규칙** | **선택.** 라벨이 가장 가볍고(외곽선 + 색), 점구름 요건이 잘 드러남. 대가: 기준값을 실물로 맞춰야 하고, 깊이 노이즈에 민감할 수 있음 |
| B. seg 색×자세 9클래스 | 규칙 튜닝은 없지만 사진·라벨이 약 3배, 누운 컵 입구 방향은 여전히 별도 |
| C. 색 모델 + 자세 모델 두 개 | 추론 두 번, 모델 둘 관리, 이점 적음 |

## 위험

- **화면 가장자리의 선 컵 (시차)**: 카메라가 컵을 비스듬히 보면 한쪽 옆면이 보여 선 컵도 사다리꼴처럼 보일 수 있다 → `lying` 오판.
  컵이 `cup_look` 화면 가운데 근처에 오도록 놓고, 실물 1단계에서 위치별로 확인한다. 문제가 크면 "컵 위로 카메라를 옮겨 한 번 더 보기"(2단계 관찰)를 추가한다 (이번 범위 아님).
- **바로 선 컵 안쪽 깊이**: RealSense 가 컵 안쪽을 못 잡는 경우가 많아 "유효 비율 30% 미만 → upright" 규칙에 기댄다. 뒤집힌 컵 윗면이 반사로 비면 upright 로 오판할 수 있다.
- 색은 조명에 따라 학습 데이터와 달라질 수 있다 → 촬영 때 시연장 조명 포함.

## 빌더에게 맡기는 것

함수 이름·파일 나눔(자세 판정을 `point_cloud.py` 에 둘지 새 파일로 둘지), 마스크 채우기 방식, 테스트 장면 그리는 법, README 문구.
