# 시뮬레이션 환경: RealSense D435i + 카메라 브라켓 설계

- 날짜: 2026-12-09
- 크기: 작은 변경 (짧은 설계)
- 참고: `~/cobot2_ws/src/m0609_rg2_bringup` (= `~/m0609_rg2_integration`, ROKEY-SPARK) 의 통합 bringup

## 목적

시뮬레이션(가상 로봇)과 실제 로봇이 **같은 로봇 모델**(M0609 + RG2 + 카메라 브라켓 + RealSense **D435i**)을 쓰게 한다.
지금 `start_sim.sh` 가 쓰는 `~/ros2_ws` 의 `bringup.launch.py` 는 카메라·브라켓이 모델에 없고, `bringup_camera.launch.py` 는
RealSense 토픽이 `/camera/camera/...` 로 나와(노드 이름 미지정) 비전 노드의 `/camera/color/...` 와 어긋난다.

## 방식

참고 bringup 은 URDF 가 D435 로 고정돼 있고 launch 가 그 URDF 경로를 바꿀 수 없다. 그래서 이 저장소에 작은 bringup 패키지를 둔다.

- **새 패키지 `cobot1_ws/src/cafe_bringup`** (ament_python, launch·URDF·RViz 설정만)
  - `urdf/cafe_robot.urdf.xacro`: `dsr_description2/xacro/m0609.urdf.xacro`(팔 + ros2_control) + `tool0`
    + RG2 (`m0609_rg2_bringup/urdf/onrobot_rg2_model_macro.xacro`, `has_bracket=true`)
    + 브라켓 링크·조인트 (참고 `realsense_bracket.urdf.xacro` 와 같은 원점, 메시는 `package://m0609_rg2_bringup/meshes/mount_bracket.stl`)
    + **`realsense2_description/_d435i.urdf.xacro` 의 `sensor_d435i`** (참고와 같은 장착 원점, `use_nominal_extrinsics=true`).
  - `launch/bringup.launch.py`: 참고 launch 와 같은 구성 — 에뮬레이터(virtual) / 실 컨트롤러(real), `ros2_control_node` + `joint_state_broadcaster` → `dsr_controller2`,
    그리퍼(virtual: `gripper_virtual_node.py`, real: OnRobot Modbus) → `gripper_joint_state_publisher.py` → `/gripper_joint_states`,
    `joint_state_publisher`(100 Hz) → `robot_state_publisher`(100 Hz), RealSense(`camera:=true` 일 때, `namespace='/'`, `name='camera'`, IMU 끔), RViz.
    인자: `mode`, `host`, `port`, `rt_host`, `camera`, `rviz`. 다른 점은 URDF 경로와 RViz 설정뿐.
  - `rviz/cafe.rviz`: 참고 `default.rviz` + `/vision/cup_cloud`(PointCloud2), `/vision/cup_pick`(Pose).
- **`scripts/cafe_env.sh`**: `DOOSAN_WS` 기본값을 `~/cobot2_ws` 로 (참고 bringup·doosan-robot2·onrobot 이 빌드돼 있음). 다른 경로는 지금처럼 `DOOSAN_WS=...` 로.
- **`scripts/start_sim.sh`**: `ros2 launch cafe_bringup bringup.launch.py mode:=… host:=… camera:=<REAL_CAMERA 또는 real 이면 true>`.
  그리퍼 상태 토픽이 모드와 상관없이 `/gripper_joint_states` 가 되므로 `GRIP_TOPIC` 분기를 없앤다 (`coffee_process` 기본값 그대로).
  `RVIZ=false` 로 RViz 를 끌 수 있게 한다.
- **`config/robot/virtual/camera_extrinsics.yaml`**: 새 URDF 의 `link_6 → camera_color_optical_frame` 공칭값으로 바꾼다 (REAL_CAMERA=1 가상 확인용).

## 하지 않는 것

Gazebo 등 물리·카메라 영상 시뮬레이션 (가상 모드의 D435i 는 모델과 TF 만, 영상은 `camera:=true` 로 실제 카메라를 꽂았을 때만), 참고 저장소 수정, `~/ros2_ws` 삭제.

## 제약·주의

- `~/cobot2_ws` 에는 수업용 `robot_control` 패키지도 있어 이 저장소의 `robot_control` 과 이름이 같다. `cafe_env.sh` 가 이 저장소를 나중에 source 하므로 이 저장소 쪽이 쓰인다.
- 가상 그리퍼(참고 버전)도 닫으면 약 7.1 mm 라 `min_grip_width_mm: 5.0` (가상) 이 그대로 맞다.

## 확인

- xacro 가 펼쳐지고 `link_6 → camera_color_optical_frame` 체인이 있다 (테스트).
- 시뮬레이터에서 주문 1건 DONE, `tf2_echo link_6 camera_color_optical_frame` 이 나온다.

## 고려한 방법

| 방법 | 판단 |
|---|---|
| **이 저장소에 작은 bringup 패키지 (D435i URDF + 참고와 같은 launch)** | **선택.** 이 저장소만으로 재현되고, 참고 저장소를 건드리지 않는다 |
| 참고 bringup 그대로 쓰기 | D435 라 요구(D435i)와 다름 |
| 참고 저장소의 URDF 를 D435i 로 직접 수정 | 남의 저장소 변경이라 다른 PC 에서 재현 안 됨 |
