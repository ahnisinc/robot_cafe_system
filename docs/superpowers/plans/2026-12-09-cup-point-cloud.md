# 컵 점구름 (Point Cloud) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** YOLO 컵 상자 안 깊이로 base 기준 점구름을 만들어 집는 점(높이·누운 컵 축)을 계산하고, 점구름과 집는 점을 RViz 용 토픽으로 낸다.

**Architecture:** 순수 함수는 새 파일 `cafe_vision/point_cloud.py` 에 두고(ROS 없음), `detection.build_response` 가 이를 엮어 응답과 컵 점구름을 함께 돌려준다. `vision_node` 는 그 점구름과 집는 점을 발행만 한다. `DetectCup.srv` 와 `coffee_process` 는 바뀌지 않는다.

**Tech Stack:** numpy, OpenCV(테스트 장면 그리기), rclpy, `sensor_msgs_py.point_cloud2`, `geometry_msgs/PoseStamped`, pytest

**Spec:** `docs/superpowers/specs/2026-12-09-cup-point-cloud-design.md`

## Global Constraints

- 단위: 위치 mm, 각도 deg (코드 안). 발행하는 ROS 메시지만 m.
- 좌표: base 기준, `T_base_cam = TF(base→link_6) @ X` (기존과 같음). K = `(fx, fy, cx, cy)`.
- 컵 점 = 테이블 높이보다 **5 mm** 넘게 높은 점. 컵 점이 **50개 미만**이면 `not_found("컵 점구름이 부족합니다")`.
- 집는 점: x, y = 컵 점 평균, z = 컵 점 높이 **상위 5% (95 퍼센타일)**.
- 누운 컵: 컵 점 x, y 주축(PCA) 방향, 부호는 키포인트 rim − bottom 방향과 같게. yaw/rim_direction 범위 약속은 기존 `geometry.pick_target` 그대로.
- 토픽: `/vision/cup_cloud` (`sensor_msgs/PointCloud2`, frame = `base_frame` 파라미터), `/vision/cup_pick` (`geometry_msgs/PoseStamped`, 위치 + z 축 yaw).
- RealSense 원본 점구름 토픽은 구독하지 않는다. mock 모드는 바뀌지 않는다.

## Review Focus

- 컵 상자가 영상 가장자리에 붙음 → 테두리 링이 잘려도 남은 부분으로 테이블 높이. (Task 1 `test_table_height_box_at_image_edge`)
- 옆 컵이 테두리 링 일부를 가림 → 중앙값이라 테이블 높이가 흔들리지 않음. (Task 1 `test_table_height_ignores_minor_obstacle_in_ring`)
- 컵 안쪽 반사로 깊이 0 구멍 → 무시. (Task 1 `test_box_points_skips_zero_depth`)
- 입구가 열린 바로 선 컵을 위에서 봄 (안쪽 바닥이 보임) → 높이는 입구 테두리. (Task 2 `test_build_response_open_cup_uses_rim_height`)
- 누운 컵 입구가 반대쪽 → rim_direction 은 반대, yaw 는 같음. (Task 2 `test_build_response_lying_axis_from_cloud`)

---

### Task 1: 점구름 순수 함수

**Files:**
- Create: `cobot1_ws/src/cafe_vision/cafe_vision/point_cloud.py`
- Test: `tests/test_point_cloud.py`

**Interfaces:**
- Consumes: `geometry.deproject`, `geometry.transform_point` 와 같은 변환 규칙 (배열로 한 번에 계산해도 됨).
- Produces:
  - `box_points(depth_mm, box, K, T_base_cam, step=2) -> np.ndarray` — shape `(N, 3)`, base mm. 상자(`x1, y1, x2, y2`)를 영상 안으로 자르고 `step` 픽셀 간격, 깊이 0 제외.
  - `table_height(depth_mm, box, K, T_base_cam, ring_px=15) -> float | None` — 상자를 `ring_px` 만큼 넓힌 영역(영상 안으로 자름)에서 상자 안쪽을 뺀 링의 유효 픽셀 base z **중앙값**. 유효 픽셀 20개 미만이면 None.
  - `cup_points(points, table_z, min_height=5.0) -> np.ndarray` — `z > table_z + min_height` 인 점.
  - `principal_axis_xy(points) -> np.ndarray` — x, y 평균을 뺀 뒤 SVD 첫 주축, 길이 1 인 2-벡터 (부호 무관).

- [ ] **Step 1: Write the failing tests** — `tests/test_point_cloud.py`

공통 장면 (두 테스트 파일이 쓰므로 이 파일에 두고 Task 2 에서 import):

```python
import numpy as np
import cv2

K = (600.0, 600.0, 320.0, 240.0)
# 카메라가 테이블 1000 mm 위에서 수직으로 내려다봄: base z = 1000 - depth, base y = -camera y
LOOK_DOWN = np.array([[1, 0, 0, 0], [0, -1, 0, 0], [0, 0, -1, 1000.0], [0, 0, 0, 1]])


def table():
    return np.full((480, 640), 1000, np.uint16)
```

테스트 (이름과 핵심 assert):

```python
def test_box_points_in_base_frame():
    pts = box_points(table(), (310, 230, 331, 251), K, LOOK_DOWN, step=1)
    assert np.allclose(pts[:, 2], 0)
    assert np.allclose(pts.mean(axis=0)[:2], 0, atol=1)   # 영상 중심 = base 원점 위

def test_box_points_skips_zero_depth():
    d = table(); d[230:251, 310:331] = 0; d[240, 320] = 1000
    assert len(box_points(d, (310, 230, 331, 251), K, LOOK_DOWN, step=1)) == 1

def test_table_height_from_ring_when_cup_fills_box():
    d = table(); d[200:280, 280:360] = 880          # 120 mm 컵 더미가 상자를 꽉 채움
    assert table_height(d, (280, 200, 360, 280), K, LOOK_DOWN) == pytest.approx(0, abs=1)

def test_table_height_ignores_minor_obstacle_in_ring():
    d = table(); d[200:280, 280:360] = 880; d[185:200, 280:330] = 900   # 링 일부를 옆 컵이 가림
    assert table_height(d, (280, 200, 360, 280), K, LOOK_DOWN) == pytest.approx(0, abs=1)

def test_table_height_box_at_image_edge():
    d = table(); d[200:280, 0:60] = 880
    assert table_height(d, (0, 200, 60, 280), K, LOOK_DOWN) == pytest.approx(0, abs=1)

def test_table_height_none_without_ring():
    assert table_height(table(), (0, 0, 640, 480), K, LOOK_DOWN) is None

def test_cup_points_drops_table():
    pts = np.array([[0, 0, 0.0], [0, 0, 4.0], [0, 0, 6.0], [0, 0, 120.0]])
    assert cup_points(pts, 0.0).tolist() == [[0, 0, 6.0], [0, 0, 120.0]]

def test_principal_axis_of_rotated_rectangle():
    t = np.radians(30)
    s = np.linspace(-60, 60, 200)
    pts = np.column_stack([s * np.cos(t), s * np.sin(t), np.zeros_like(s)])
    pts[:, :2] += np.random.default_rng(0).normal(0, 3, (200, 2))
    axis = principal_axis_xy(pts)
    assert abs(np.dot(axis, [np.cos(t), np.sin(t)])) == pytest.approx(1, abs=0.01)
```

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m pytest tests/test_point_cloud.py -q`
Expected: FAIL (`ModuleNotFoundError: cafe_vision.point_cloud`)

- [ ] **Step 3: Implement** the four functions in `point_cloud.py` (numpy only; 픽셀 격자는 `np.mgrid`, 역투영은 `deproject` 와 같은 식을 배열로).

- [ ] **Step 4: Run tests**

Run: `python3 -m pytest tests/test_point_cloud.py -q` → PASS

- [ ] **Step 5: Commit**

```bash
git add cobot1_ws/src/cafe_vision/cafe_vision/point_cloud.py tests/test_point_cloud.py
git commit -m "feat(cafe_vision): cup-region point cloud helpers (box points, table height, PCA axis)"
```

---

### Task 2: `build_response` 를 점구름 기반으로

**Files:**
- Modify: `cobot1_ws/src/cafe_vision/cafe_vision/detection.py` (`build_response`)
- Modify: `tests/test_vision_node_logic.py` (기존 `build_response` 테스트 4개를 아래 장면으로 교체, mock·compressedDepth 테스트는 그대로)

**Interfaces:**
- Consumes: Task 1 의 네 함수, 기존 `top_depth`, `deproject`, `transform_point`, `pick_target`.
- Produces: `build_response(candidate, depth_mm, K, T_base_cam) -> tuple[dict, np.ndarray]` — 응답 dict(키는 기존과 같음)와 컵 점구름 `(N, 3)` base mm. 찾지 못하면 `(not_found(...), np.empty((0, 3)))`. `MIN_CUP_POINTS = 50`.

- [ ] **Step 1: Write the failing tests** — `test_vision_node_logic.py` 에서 `from test_point_cloud import K, LOOK_DOWN, table` 사용 (`tests/` 는 conftest 로 경로에 있음; 안 되면 같은 상수를 이 파일에 둔다). 장면은 `cv2.circle` / `cv2.fillPoly` 로 그린다.

```python
def test_build_response_inverted_stack_height():
    d = table(); cv2.circle(d, (320, 240), 40, 880, -1)           # 120 mm 더미
    c = cand("inverted", (275, 195, 365, 285))
    r, cloud = build_response(c, d, K, LOOK_DOWN)
    assert r["found"] and np.allclose(r["position"], [0, 0, 120], atol=3)
    assert len(cloud) >= 50 and (cloud[:, 2] > 5).all()

def test_build_response_open_cup_uses_rim_height():
    d = table(); cv2.circle(d, (320, 240), 40, 900, -1); cv2.circle(d, (320, 240), 30, 990, -1)
    r, _ = build_response(cand("upright", (275, 195, 365, 285)), d, K, LOOK_DOWN)
    assert r["position"][2] == pytest.approx(100, abs=3)

def test_build_response_lying_axis_from_cloud():
    # 영상에서 -30°(y 아래 기준) 로 그린 직사각형 = base 에서 +30° (LOOK_DOWN 이 y 를 뒤집음)
    d = table(); cv2.fillPoly(d, [rotated_rect((320, 240), 120, 50, -30)], 940)
    rim, bottom = end_points((320, 240), 50, -30)                 # 직사각형 양 끝 픽셀
    r, _ = build_response(cand("lying", (250, 190, 390, 290), rim, bottom), d, K, LOOK_DOWN)
    assert r["yaw"] == pytest.approx(30, abs=2) and r["rim_direction"] == pytest.approx(30, abs=2)
    r, _ = build_response(cand("lying", (250, 190, 390, 290), bottom, rim), d, K, LOOK_DOWN)
    assert r["yaw"] == pytest.approx(30, abs=2) and r["rim_direction"] == pytest.approx(-150, abs=2)

def test_build_response_too_few_cup_points():
    r, cloud = build_response(cand("upright", (300, 220, 340, 260)), table(), K, LOOK_DOWN)
    assert not r["found"] and "점구름" in r["message"] and len(cloud) == 0

def test_build_response_not_found_without_candidate():
    r, cloud = build_response(None, table(), K, LOOK_DOWN)
    assert not r["found"] and len(cloud) == 0
```

`cand(state, box, rim=(0,0)…)`, `rotated_rect(center, length, width, deg)`, `end_points(center, half_len, deg)` 는 이 테스트 파일의 작은 도우미 (`cv2.boxPoints` 사용). 기존 "누운 컵 키포인트 (0,0) → not_found" 테스트는 반환값만 `r, _ =` 로 고쳐 유지.

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m pytest tests/test_vision_node_logic.py -q`
Expected: FAIL (`build_response` 가 dict 하나만 돌려줌 / 높이가 깊이 한 값 기준)

- [ ] **Step 3: Implement** — 키포인트 (0,0) 검사는 지금처럼 맨 앞. 그다음 순서:

```
points = box_points(...)
table_z = table_height(...)
if table_z is None and len(points): table_z = 5th percentile of points z    # 링이 없을 때만
cup = cup_points(points, table_z)   (table_z 가 None 이면 빈 배열)
if len(cup) < MIN_CUP_POINTS: return not_found("컵 점구름이 부족합니다"), empty
center = [mean x, mean y, 95th percentile z]
lying:  z_cam = top_depth(depth, box)  →  rim/bottom 픽셀을 그 깊이로 역투영해 base xy (기존 방식)
        axis = principal_axis_xy(cup); rim−bottom 과 내적이 음수면 axis = −axis
        rim3 = center + [axis, 0] * 10,  bottom3 = center − [axis, 0] * 10
그 외:  rim3 = bottom3 = center
position, yaw, rim_direction = pick_target(state, center, rim3, bottom3)
```

`top_depth` 가 None 이면 누운 컵은 기존처럼 `not_found("컵 깊이를 읽지 못했습니다")`.

- [ ] **Step 4: Run all tests**

Run: `python3 -m pytest tests -q` → 전부 PASS

- [ ] **Step 5: Commit**

```bash
git add cobot1_ws/src/cafe_vision/cafe_vision/detection.py tests/test_vision_node_logic.py
git commit -m "feat(cafe_vision): grasp point and lying-cup axis from cup point cloud"
```

---

### Task 3: 점구름·집는 점 발행과 RViz 안내

**Files:**
- Modify: `cobot1_ws/src/cafe_vision/cafe_vision/vision_node.py`
- Modify: `cobot1_ws/src/cafe_vision/package.xml` (`<exec_depend>sensor_msgs_py</exec_depend>`, `<exec_depend>geometry_msgs</exec_depend>`)
- Modify: `cobot1_ws/src/cafe_vision/README.md` (새 절 "RViz 에서 컵 점구름 보기")

**Interfaces:**
- Consumes: Task 2 의 `build_response -> (dict, cloud)`.
- Produces: 토픽 `/vision/cup_cloud`, `/vision/cup_pick` (Global Constraints).

- [ ] **Step 1: Implement**
  - `_setup_camera` 에서 두 퍼블리셔 생성 (실제 모드에서만; mock 은 그대로).
  - `_detect`: `result, cloud = build_response(...)`. `result["found"]` 이면
    - `point_cloud2.create_cloud_xyz32(header, (cloud / 1000.0).tolist())`, `header.frame_id = self.p["base_frame"]`, `header.stamp = now`
    - `PoseStamped`: 위치 `position / 1000`, 자세 `Rotation.from_euler("z", yaw, degrees=True).as_quat()` (x, y, z, w)
  - `_detect` 는 지금처럼 응답 dict 만 돌려준다.
  - README: bringup 의 RViz 에서 Fixed Frame `base_link`(또는 `world`), Add → By topic → `/vision/cup_cloud` (PointCloud2), `/vision/cup_pick` (Pose). `ros2 service call /vision/detect_cup cafe_interfaces/srv/DetectCup` 할 때마다 갱신. 실제 카메라 없이는 mock 이라 안 보인다는 한 줄.

- [ ] **Step 2: Build and smoke-check**

Run:
```bash
cd cobot1_ws && colcon build --symlink-install --packages-select cafe_vision && cd ..
source scripts/cafe_env.sh && python3 -c "import cafe_vision.vision_node"
python3 -m pytest tests -q
```
Expected: 빌드 성공, import 오류 없음, 테스트 전부 PASS.
mock 모드 회귀 확인: `./scripts/start_sim.sh` 로 아메리카노 1건 → DONE (mock 경로는 바뀌지 않았으므로 기존과 같아야 함).

- [ ] **Step 3: Commit**

```bash
git add cobot1_ws/src/cafe_vision
git commit -m "feat(cafe_vision): publish cup point cloud and pick pose for RViz"
```

실제 카메라 확인(사람, 하드웨어 있을 때): `REAL_CAMERA=1 ./scripts/start_sim.sh` → 서비스 호출 → RViz 에 컵 모양 점구름과 화살표. 캘리브레이션 전에는 위치가 맞지 않는 것이 정상.
