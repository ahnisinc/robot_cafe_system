# 컵 색 seg 탐지 + D435i 시뮬레이션 환경 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 주문 메뉴의 색 컵을 YOLO seg 로 찾아 점구름으로 자세를 판정해 집고, 시뮬레이션·실물이 D435i + 브라켓이 달린 같은 로봇 모델을 쓰게 한다.

**Architecture:** 색은 레시피 → `CupPicker` → `DetectCup.color` 로 내려간다. `vision_node` 는 seg 후보를 색으로 거르고, 마스크 점구름의 순수 함수(`point_cloud.py`)로 자세·집는 점을 정한다. 로봇 모델·launch 는 새 패키지 `cafe_bringup` 에 둔다.

**Tech Stack:** ROS 2 Jazzy (rclpy, xacro, realsense2_description, dsr_description2, m0609_rg2_bringup), numpy, OpenCV, ultralytics(seg, 실물만), pytest

**Spec:** `docs/superpowers/specs/2026-12-09-cup-color-seg-design.md`, `docs/superpowers/specs/2026-12-09-sim-d435i-bracket-design.md`

## Global Constraints

- 색 클래스 순서: `COLORS = ("yellow", "blue", "red")`. 메뉴: americano `blue`, latte `yellow`, cappuccino `red`.
- 자세 기준값 (한 곳 상수): `LYING_TAPER_MM = 8.0`, `HOLLOW_MM = 15.0`, 중심부 = 반지름 40%, 중심부 유효 비율 기준 0.3. 컵 점 = 테이블 + 5 mm 초과, 50개 미만이면 not_found.
- 다른 색 컵으로 대신 집지 않는다. 누운 컵 입구 방향이 애매하면(사다리꼴 아님) 누운 컵으로 보지 않는다.
- `DetectCup`: 요청 `string color` (빈 값 = 아무 색), 응답 `string color` 추가. 나머지 응답 의미 그대로.
- mock: `color` 키가 없으면 모든 색 요청에 답하고 응답 color = 요청 색; 있으면 다를 때 not_found.
- bringup: `cafe_bringup/launch/bringup.launch.py` 인자 `mode, host, port, rt_host, camera, rviz`. RealSense 노드 `namespace='/'`, `name='camera'`, IMU 끔. 그리퍼 상태는 모드와 상관없이 `/gripper_joint_states`.
- `DOOSAN_WS` 기본값 `~/cobot2_ws`.

## Review Focus

- 화면 가장자리의 선 컵(시차) → 사다리꼴로 보여 lying 오판 가능. 테스트로는 못 잡음 → 실물 1단계에서 확인 (README 에 명시).
- 요청 색 컵이 없고 다른 색만 있음 → not_found, 다른 색을 집지 않음. (Task 4 `test_build_candidates_filtered_by_color` 성격의 vision 테스트)
- 바로 선 컵 안쪽 깊이가 0 → upright. (Task 3 `test_standing_upright_when_inside_has_no_depth`)
- 레시피에 `cup_color` 없음 → 아무 색. (Task 2 `test_vision_pick_without_color_passes_empty`)
- 가상 모드에서 카메라 없이도 bringup 이 뜨고 TF 에 카메라 프레임이 있음. (Task 1 확인 단계)

---

### Task 1: `cafe_bringup` (D435i + 브라켓 모델, 통합 launch) 와 시뮬레이터 연결

**Files:**
- Create: `cobot1_ws/src/cafe_bringup/{package.xml,setup.py,setup.cfg,resource/cafe_bringup,cafe_bringup/__init__.py}`
- Create: `cobot1_ws/src/cafe_bringup/urdf/cafe_robot.urdf.xacro`, `launch/bringup.launch.py`, `rviz/cafe.rviz`
- Modify: `scripts/cafe_env.sh` (DOOSAN_WS 기본값), `scripts/start_sim.sh` (cafe_bringup 사용, GRIP_TOPIC 제거, RVIZ), `config/robot/virtual/camera_extrinsics.yaml` (URDF 공칭값), `scripts/check_project.py`, `tests/test_project_structure.py` (패키지 목록), `README.md`
- Test: `tests/test_cafe_bringup_urdf.py`

**Interfaces:**
- Produces: URDF 링크 `link_6 → tool0 → bracket_link → camera_link → … → camera_color_optical_frame`, `rg2_finger_joint`. launch 인자 위 Global Constraints.

- [ ] **Step 1: Write the failing test** `tests/test_cafe_bringup_urdf.py` — `xacro` 를 subprocess 로 돌려(`ros2` 환경 없으면 `pytest.skip`) 결과 URDF 를 파싱:
  - `test_urdf_has_d435i_on_bracket`: 링크에 `bracket_link`, `camera_link`, `camera_color_optical_frame`, `camera_imu_optical_frame`(D435i 만 있음) 존재, `camera_link` 의 부모 조인트 부모가 `bracket_link`.
  - `test_urdf_camera_chain_from_link_6`: 조인트 체인을 따라 `camera_color_optical_frame` → … → `link_6` 에 도달.
- [ ] **Step 2: Run → FAIL** (`cafe_bringup` 없음)
- [ ] **Step 3: Implement** 패키지 (참고 `~/m0609_rg2_integration/src/m0609_rg2_bringup` 의 `bringup.launch.py`, `m0609_with_rg2_camera.urdf.xacro`, `realsense_bracket.urdf.xacro` 와 같은 구성·원점; `sensor_d435i` 로 교체; RViz 는 참고 `default.rviz` + `/vision/cup_cloud`, `/vision/cup_pick`). 빌드: `colcon build --symlink-install --packages-select cafe_bringup`.
- [ ] **Step 4: Run → PASS**, 그리고 `camera_extrinsics.yaml`(virtual) 을 새 URDF 의 `link_6 → camera_color_optical_frame` 값으로 갱신.
- [ ] **Step 5: Sim check**: `./scripts/start_sim.sh` → resume/start → 아메리카노 1건 DONE, `ros2 run tf2_ros tf2_echo link_6 camera_color_optical_frame` 출력. 종료는 자기 백그라운드 작업만.
- [ ] **Step 6: Commit** `feat(cafe_bringup): M0609 + RG2 + bracket + D435i model and bringup for sim and real`

### Task 2: 주문 → 컵 색 전달

**Files:**
- Modify: `cobot1_ws/src/cafe_interfaces/srv/DetectCup.srv`, `coffee_process/{process_executor.py,cup_picker.py,ros_clients.py}`, `config/recipes/*.yaml`, `cafe_vision/{vision_node.py,detection.py}` (mock 색 처리, not_found 에 color)
- Test: `tests/test_cup_picker.py`, `tests/test_process_runner.py` (FakePicker 시그니처), `tests/test_vision_node_logic.py` (mock 색)

**Interfaces:**
- `ProcessExecutor`: `picker.run(checkpoint, report, step.get("cup_color", ""))`
- `CupPicker.run(checkpoint, report, color="")`, 보고 `f"컵 탐지: {color} {state}"` (color 없으면 응답 color), 실패 `f"{color} 컵을 찾지 못했습니다: …"` (color 없으면 기존 문구)
- `VisionClient.detect_cup(color="")`, FIELDS 에 `color`
- `detection.mock_response(mock: dict, color: str) -> dict` (Global Constraints 의 mock 규칙), `not_found()` 에 `"color": ""`

- [ ] **Step 1: Failing tests**:
  - `test_picker_passes_color_to_vision`: FakeVision 이 받은 color == "blue", report == `["컵 탐지: blue inverted"]`.
  - `test_picker_not_found_names_color`: 실패 메시지에 "blue 컵을 찾지 못했습니다".
  - `test_vision_pick_without_color_passes_empty` (process_runner): FakePicker 가 color "" 로 불림; `test_vision_pick_passes_recipe_color`: 단계에 `cup_color: red` → "red".
  - `test_mock_without_color_answers_any`: `mock_response({...no color}, "red")["color"] == "red"` and found; `test_mock_with_other_color_is_not_found`.
  - `test_recipes_have_cup_colors`: americano blue, latte yellow, cappuccino red.
- [ ] **Step 2: Run → FAIL**
- [ ] **Step 3: Implement**; `cafe_interfaces` 재빌드 (`colcon build --packages-select cafe_interfaces coffee_process cafe_vision`).
- [ ] **Step 4: Run all tests → PASS**
- [ ] **Step 5: Commit** `feat: order menu picks its cup color (recipe cup_color → DetectCup.color)`

### Task 3: 마스크 점구름과 자세 판정 (순수 함수)

**Files:**
- Modify: `cobot1_ws/src/cafe_vision/cafe_vision/point_cloud.py`
- Test: `tests/test_point_cloud.py`

**Interfaces:**
- `mask_points(depth_mm, mask, K, T_base_cam, step=2) -> (N,3)` (상자 대신 bool 마스크; `box_points` 대체)
- `table_height(depth_mm, mask, K, T_base_cam, ring_px=15) -> float | None` (마스크를 `cv2.dilate` 한 테두리, 유효 20 미만 None)
- `end_widths(cup, axis) -> (float, float)`: 주축 + 방향 끝 30%, − 방향 끝 30% 구간의 부축 방향 폭(5~95 퍼센타일 범위, mm)
- `inner_profile(depth_mm, mask, K, T_base_cam, inner=0.4) -> (valid_ratio: float, median_z: float | None)`: 마스크 픽셀 중심에서 등가 반지름의 40% 이내 픽셀의 유효 깊이 비율과 base z 중앙값
- `classify_state(cup, top_z, inner, taper_mm=LYING_TAPER_MM, hollow_mm=HOLLOW_MM) -> (state, axis_or_None, features: dict)`: lying 이면 axis 는 입구 쪽을 향한 2-벡터

- [ ] **Step 1: Failing tests** (LOOK_DOWN 장면, `cv2` 로 그림):
  - `test_mask_points_and_table_from_mask_ring` (원 마스크, 컵 높이 120 → table ≈ 0)
  - `test_lying_trapezoid_is_lying_with_rim_at_wide_end` (영상에서 넓은 쪽이 +x 인 사다리꼴, 깊이 940 → state lying, axis·(1,0) > 0.9)
  - `test_round_standing_cup_is_not_lying` (원, |taper| < 8)
  - `test_standing_inverted_flat_top` (원 깊이 880 전체 → inverted)
  - `test_standing_upright_hollow` (바깥 고리 900, 안쪽 990 → upright)
  - `test_standing_upright_when_inside_has_no_depth` (안쪽 0 → upright)
- [ ] **Step 2: Run → FAIL**
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run → PASS**
- [ ] **Step 5: Commit** `feat(cafe_vision): cup state from mask point cloud (taper → lying, hollow → upright)`

### Task 4: seg 탐지기와 응답 (색 필터 + 자세)

**Files:**
- Modify: `cafe_vision/{detector.py,detection.py,vision_node.py}`, `cafe_vision/training/cup.yaml`, `cafe_vision/README.md`
- Test: `tests/test_vision_node_logic.py`, `tests/test_training_config.py`, `tests/test_detector.py` (새)

**Interfaces:**
- `detector.COLORS`; `YoloCupDetector.detect(color_bgr) -> [{"color", "conf", "mask"}]` (`result.masks.xy` 다각형을 영상 크기 bool 마스크로 채움, masks 없으면 [])
- `detection.pick_candidate(candidates, color, threshold) -> dict | None` (색 일치 + 기준 이상 중 최고)
- `build_response(candidate, depth_mm, K, T_base_cam) -> (dict, cloud)`: 응답에 `color`, `state` (판정 결과), 위치·yaw·rim_direction, `message` = `f"{color} {state} ({conf:.2f}) taper {t:.0f}mm hollow {h:.0f}mm"`
- vision_node: `cb_detect` 가 `request.color` 사용, 후보 없을 때 `not_found(f"{color} 컵이 보이지 않습니다")`

- [ ] **Step 1: Failing tests**: detector (가짜 model 결과로 마스크·색), `pick_candidate` 색 필터, `build_response` 가 lying/upright/inverted 장면에서 state·rim_direction·color, `test_dataset_config_matches_colors` (`names` = COLORS, `kpt_shape` 없음)
- [ ] **Step 2: Run → FAIL**
- [ ] **Step 3: Implement** (키포인트 경로·`box_points` 삭제)
- [ ] **Step 4: Run all → PASS**, `colcon build` 후 mock 모드 vision_node 서비스 호출 (color 요청) 확인
- [ ] **Step 5: Commit** `feat(cafe_vision): YOLO-seg color classes, state from point cloud`

### Task 5: 문서와 전체 확인

**Files:** `cobot1_ws/src/cafe_vision/README.md` (학습: seg, 라벨: 외곽선 + 색, 자세 기준값 맞추기, 시차 위험), `README.md`, `docs/CUP_VISION_WORK_SUMMARY.md` (변경 요약)

- [ ] **Step 1:** 문서 갱신
- [ ] **Step 2:** 전체 테스트, 시뮬레이터 주문 3메뉴 각 1건 DONE (mock 색 없음)
- [ ] **Step 3: Commit** `docs: color-seg vision and cafe_bringup`
