# cafe_vision

손목 RealSense 카메라로 종이컵을 찾아 로봇이 집을 좌표를 계산하는 패키지입니다.
비전 관련 코드는 모두 이 패키지에만 있고, 다른 패키지는 `/vision/detect_cup` 서비스로만 사용합니다.

| 노드 | 역할 |
|---|---|
| `vision_node` | `/vision/detect_cup` 서비스. 요청 색(red / green / blue)의 컵을 찾아 자세(upright / inverted / lying)와 base 기준 집는 점 |
| `calibrate_node` | 체커보드 핸드-아이 캘리브레이션 (카메라가 손목에 어떻게 달렸는지) |
| `capture_node` | 학습용 사진 촬영 |

| 코드 | 역할 |
|---|---|
| `geometry.py` | 픽셀 → 3D, TF → 행렬, 집는 점 계산 (순수 함수) |
| `detection.py` | 요청 색 후보 고르기, 후보 → 서비스 응답, mock 응답 |
| `point_cloud.py` | 마스크 안 깊이 → 컵 점구름, 테이블 높이, 자세 판정 (순수 함수) |
| `detector.py` | YOLO11n-seg 추론: 색 × 자세 클래스 + 마스크 (ultralytics 는 여기서만 사용) |
| `hand_eye.py` | 체커보드 포즈, 핸드-아이 계산, 검증 편차 |

실제 로봇에서 쓰기까지의 순서: **설치 → 핸드-아이 캘리브레이션 → 데이터 촬영·라벨링·학습 → 실행**.
시뮬레이션(`scripts/start_sim.sh`)은 카메라 없이 mock 결과를 쓰므로 아래 과정이 필요 없습니다.

## 1. 설치

YOLO(ultralytics)는 실제 탐지에만 필요합니다 (설치는 3절). numpy 2 가 설치되면 ROS 의 cv_bridge 가 깨지므로 반드시 `numpy<2` 로 고정합니다.

카메라 영상은 네트워크 부담을 줄이려고 압축 토픽으로 받습니다 (컬러 `/camera/color/image_raw/compressed`, 깊이 `/camera/aligned_depth_to_color/image_raw/compressedDepth`, png 무손실).
카메라를 띄우는 PC에 압축 플러그인이 있어야 이 토픽이 생깁니다.

```bash
sudo apt install ros-jazzy-image-transport-plugins
ros2 topic list | grep -E "compressed(Depth)?$"   # 두 토픽이 보여야 함
```

## 2. 핸드-아이 캘리브레이션

카메라 좌표를 로봇 좌표로 바꾸려면 **카메라가 손목(`link_6`)에 어떤 위치·방향으로 달려 있는지(X)** 를 알아야 합니다.
URDF 의 장착값은 실측값이 아니므로 체커보드로 직접 구합니다. 이 노드는 로봇을 움직이지 않습니다.

1. **보드 준비**: 체커보드를 인쇄해 테이블에 단단히 고정합니다 (캘리브레이션 중 움직이면 안 됨).
   `calibration/board.yaml` 의 내부 코너 수(`cols`, `rows`)와 칸 크기(`square_mm`, 자로 실측)를 맞춥니다.
2. **실행** (저장소 루트에서, 각각 다른 터미널)

   ```bash
   source scripts/cafe_env.sh
   ros2 launch cafe_bringup bringup.launch.py mode:=real host:=<로봇 IP> camera:=true
   ros2 run cafe_vision calibrate_node --ros-args \
       -p output_file:=$PWD/config/robot/real/camera_extrinsics.yaml
   ```
3. **촬영**: 티치펜던트나 직접 교시로 로봇을 옮겨 보드 전체가 화면에 보이게 하고, 로봇이 멈춘 상태에서 Enter.
   - 15장 이상, 보드를 보는 각도를 다양하게(기울기 ±30° 안팎, 손목 회전 섞기). 거리만 바꾼 샘플은 도움이 적습니다.
   - "체커보드를 찾지 못했습니다"가 나오면 보드가 잘리지 않게 다시 찍습니다.
4. **계산**: `q` 를 누르면 결과와 검증 편차를 출력하고 `output_file` 에 저장합니다.
   - 보드 위치 편차가 5 mm 를 넘으면 경고합니다. 샘플을 다시 찍는 것을 권장합니다.
   - 원본 샘플(영상, 행렬)은 `log/calibration/<날짜>/` 에 남습니다.
5. **확인**: 실제 로봇 시험 0단계로, 비전으로 계산한 보드 코너 위치 50 mm 위로 로봇을 보내 눈으로 맞는지 확인합니다.

이전 실습 캘리브레이션 결과(OpenCV, TCP 기준 4×4, mm)는 `calibration/T_gripper2camera.npy` 에 참고용으로 있습니다. 이 노드의 결과(link_6 기준)와 기준점이 달라 그대로 쓰지 않습니다.

TF 프레임 이름이 다르면 `-p base_frame:=... -p flange_frame:=...` 로 바꿉니다 (`ros2 run tf2_ros tf2_echo base_link link_6` 로 확인).

## 3. 모델 (팀 학습 YOLO11n-seg)

팀에서 학습한 **YOLO11n-seg** 모델을 씁니다. 규격: [docs/CUP_MODEL_SPEC.md](../../../docs/CUP_MODEL_SPEC.md).

- 클래스 9개 = 색 × 자세: `red / green / blue` × `upright / fallen / inverted` (순서는 `training/cup.yaml`, `detector.CLASS_NAMES`).
  `fallen` 은 이 프로젝트의 `lying` 과 같습니다.
- 메뉴마다 컵 색이 정해져 있고(레시피 `cup_color`: 아메리카노 blue, 라떼 green, 카푸치노 red), 주문한 메뉴의 색 컵만 집습니다.
- 학습 영상은 640×480 이라 카메라 컬러도 640×480 으로 받습니다 (`cafe_bringup` launch).
- 추론 설정은 규격서와 같습니다: `imgsz=640, conf=0.25, iou=0.70, retina_masks=True, agnostic_nms=True` (`detector.PREDICT_ARGS`).
- 모델 파일은 `models/cup_pose.pt` 입니다 (실행 스크립트가 이 이름을 찾음, 팀 학습 v2 모델을 저장소에 포함). 다시 학습하면 이 파일을 바꿉니다.
  다른 클래스 구성의 모델이면 vision_node 가 시작할 때 거부합니다.
- ultralytics 는 AGPL-3.0 입니다.

설치 (규격서의 `opencv-python` 은 ROS 의 OpenCV·cv_bridge 와 충돌하므로 설치하지 않습니다):

```bash
pip install --break-system-packages --user "ultralytics==8.4.40" "numpy<2"
python3 -c "import cv_bridge, numpy, ultralytics; print('ok', numpy.__version__)"   # numpy 1.x
```

다시 학습할 때: `cup_look` 자세(위에서 내려다봄)에서 `ros2 run cafe_vision capture_node` 로 640×480 사진을 모으고,
컵마다 외곽선 + 색×자세 클래스를 라벨링해 `yolo segment train data=cobot1_ws/src/cafe_vision/training/cup.yaml model=yolo11n-seg.pt imgsz=640` 로 학습합니다.

**탐지 확인** (로봇을 움직이지 않음)

   ```bash
   ros2 run cafe_vision vision_node --ros-args \
       -p model_path:=$PWD/cobot1_ws/src/cafe_vision/models/cup_pose.pt \
       -p extrinsics_file:=$PWD/config/robot/real/camera_extrinsics.yaml
   ros2 service call /vision/detect_cup cafe_interfaces/srv/DetectCup "{color: blue}"
   ```
   출력된 `position` 을 자로 잰 실제 컵 위치와, `state` 를 실제 자세와 비교합니다.

### 자세와 점구름

- **색과 누움 여부는 모델**이 정합니다.
- **바로 섬 / 뒤집힘은 점구름**(가운데가 패였나)이 정합니다. 실물(2026-12-10)에서 모델이 위에서 본 바로 선 컵을
  inverted 로 판정했고, 점구름은 가운데 약 90 mm 패임으로 맞게 upright 로 봤습니다.
- 누운 컵의 입구 쪽은 점구름(넓은 쪽)으로 정하고, 양 끝 폭 차이가 `LYING_TAPER_MM` 보다 작아 모르면 집지 않습니다.
- 응답 `message` 에 `model <모델 자세> cloud <점구름 판정>` 과 잰 값이 함께 찍힙니다.
- 화면 가장자리에 잘린 컵은 위치·모양이 틀려 쓰지 않습니다 → `cup_look` 에서 컵이 화면 안쪽에 오도록 티칭합니다.

점구름 판정 규칙 (모델이 자세를 주지 않을 때는 이 규칙만 씀):

| 판정 | 근거 | 기준값 (`point_cloud.py` 맨 위) |
|---|---|---|
| `lying` | 모양이 사다리꼴(주축 양 끝 폭 차이, 넓은 쪽이 입구)이고 높이가 낮음(누운 컵은 입구 지름보다 높을 수 없음) | `LYING_TAPER_MM` (8), `MAX_LYING_HEIGHT_MM` (85) |
| `upright` | 가운데가 패였거나(입구 안쪽) 가운데 깊이가 거의 안 잡힘 | `HOLLOW_MM` (15), `MIN_INNER_VALID` (0.3) |
| `inverted` | 그 외 (막힌 바닥이 가장 높고 평평) | |

응답 `message` 에 잰 값이 찍힙니다 (예: `blue inverted (0.91) taper 2mm hollow 1mm inner 98%`).
실물 1단계에서 자세별로 `ros2 service call` 을 몇 번씩 해 보고, 세 자세가 갈리도록 기준값을 맞춥니다.

**주의 (시차)**: 화면 가장자리에 있는 선 컵은 비스듬히 보여 한쪽 옆면이 보이고, 사다리꼴로 잡혀 `lying` 으로 오판할 수 있습니다.
컵을 `cup_look` 화면 가운데 근처에 두고, 위치를 바꿔 가며 확인하세요.

### RViz 로 탐지 결과 보기 (Point Cloud)

집는 점은 YOLO seg 마스크 안 깊이로 만든 **컵 점구름**에서 구합니다 (`point_cloud.py`):
마스크 바깥 테두리 높이를 테이블로 보고 그보다 5 mm 높은 점만 컵으로 남겨, 중심(x, y)과 맨 위 높이(z),
누운 컵은 점구름 주축과 넓은 쪽(입구)으로 컵 방향을 계산합니다. 탐지할 때마다 아래 두 토픽이 갱신됩니다.

| 토픽 | 타입 | 내용 |
|---|---|---|
| `/vision/cup_cloud` | `sensor_msgs/PointCloud2` | 컵으로 남긴 점 (`base_link` 기준) |
| `/vision/cup_pick` | `geometry_msgs/PoseStamped` | 집는 점과 그리퍼 yaw (화살표) |

`cafe_bringup` 이 띄우는 RViz 설정(`cafe.rviz`)에 두 토픽이 이미 들어 있습니다 (Fixed Frame `base_link`).
`ros2 service call /vision/detect_cup cafe_interfaces/srv/DetectCup "{color: blue}"` 를 부르면 보입니다.
시뮬레이션의 mock 모드는 카메라가 없어 발행하지 않습니다 (`REAL_CAMERA=1` 또는 실제 모드에서만).

## 4. 실제 로봇 전 꼭 확인할 것

- **TCP = 그리퍼 손가락 끝 중심**: 비전이 주는 집는 점, `cup_grasp.yaml` 의 오프셋, `poses.yaml` 의 `workspace` z 하한은 모두
  컨트롤러의 활성 TCP 가 그리퍼 손가락 끝 중심이라고 가정합니다. 티치펜던트에서 RG2 TCP 를 등록·활성화한 뒤 사용하세요.
  플랜지 TCP 상태로 실행하면 손가락이 모든 목표점보다 그리퍼 길이만큼 아래로 내려가 테이블과 충돌합니다.
- **빈 그리퍼 감지**: 그리퍼를 닫을 때마다 손가락이 멈출 때까지 기다린 뒤 폭(`/gripper_joint_states` 각도에서 계산)이
  `cup_grasp.yaml` 의 `min_grip_width_mm` 보다 좁으면 컵을 놓친 것으로 보고 주문을 실패시킵니다. 실물 3단계에서
  `log/real/coffee.log` 의 `그리퍼 닫힘: 폭 … mm` 를 보고 값을 맞추세요 (종이컵을 세게 쥐면 찌그러져 폭이 줄어듭니다).
- **내려놓는 높이**: 바로 세운 뒤 TCP 와 컵 바닥 사이 거리는 상태마다 다릅니다. `cup_grasp.yaml` 의 상태별 `place_offset` 으로
  `station_position` 높이를 보정해, 컵이 떨어지거나 눌리지 않게 맞춥니다.
