"""로봇 카페 bringup: M0609 + RG2 + 카메라 브라켓 + RealSense D435i (가상 / 실제 공통).

참고: ~/m0609_rg2_integration (m0609_rg2_bringup) bringup.launch.py 와 같은 구성.
다른 점은 URDF(cafe_robot.urdf.xacro, D435i)와 RViz 설정(비전 토픽 포함)뿐.

  ros2 launch cafe_bringup bringup.launch.py
  ros2 launch cafe_bringup bringup.launch.py camera:=true
  ros2 launch cafe_bringup bringup.launch.py mode:=real host:=192.168.1.100 camera:=true

그리퍼 상태는 모드와 상관없이 /gripper_joint_states (rg2_finger_joint) 로 나온다.
"""

import os

from ament_index_python.packages import PackageNotFoundError, get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, RegisterEventHandler
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit
from launch.substitutions import Command, FindExecutable, LaunchConfiguration, PathJoinSubstitution, PythonExpression
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare


REQUIRED = {
    "dsr_description2": "팔 URDF + ros2_control",
    "dsr_controller2": "컨트롤러 설정",
    "dsr_bringup2": "DRCF 에뮬레이터 (mode:=virtual)",
    "m0609_rg2_bringup": "RG2 모델·브라켓 메시·그리퍼 노드",
    "onrobot_rg_control": "실제 RG2 드라이버 (mode:=real)",
    "realsense2_description": "D435i 모델",
}


def check_dependencies():
    """xacro 안쪽의 PackageNotFoundError 대신 무엇을 설치할지 알려 주고 멈춘다."""

    missing = []
    for package, why in REQUIRED.items():
        try:
            get_package_share_directory(package)
        except PackageNotFoundError:
            missing.append(f"  - {package} ({why})")

    if missing:
        raise RuntimeError(
            "로봇 bringup 에 필요한 패키지를 찾을 수 없습니다:\n" + "\n".join(missing) + "\n\n"
            "저장소 루트에서 외부 의존 패키지를 받고 빌드한 뒤 다시 실행하세요:\n"
            "  ./scripts/setup_deps.sh && ./scripts/build.sh && source scripts/cafe_env.sh\n"
            "(realsense2_description 은 sudo apt install ros-jazzy-realsense2-description)"
        )


def generate_launch_description():

    check_dependencies()
    share = get_package_share_directory("cafe_bringup")

    args = [
        DeclareLaunchArgument("mode", default_value="virtual", choices=["virtual", "real"],
                              description="virtual=DRCF 에뮬레이터 | real=실 컨트롤러"),
        DeclareLaunchArgument("host", default_value="192.168.1.100",
                              description="실기 로봇 IP (virtual 이면 127.0.0.1)"),
        DeclareLaunchArgument("port", default_value="12345"),
        DeclareLaunchArgument("rt_host", default_value="192.168.137.50"),
        DeclareLaunchArgument("camera", default_value="false", choices=["true", "false"],
                              description="RealSense 드라이버 기동 여부 (mode 와 무관)"),
        DeclareLaunchArgument("pointcloud", default_value="true", choices=["true", "false"],
                              description="RealSense 점구름(/camera/depth/color/points) 발행 여부"),
        DeclareLaunchArgument("octomap", default_value="true", choices=["true", "false"],
                              description="OctoMap 장애물 맵 노드 기동 여부 (camera:=true 일 때 동작)"),
        DeclareLaunchArgument("gripper_force", default_value="50",
                              description="RG2 파지 힘 (0.1 N 단위, 50 = 5.0 N, 최대 400)"),
        DeclareLaunchArgument("rviz", default_value="true"),
    ]

    mode = LaunchConfiguration("mode")
    is_real = PythonExpression(["'", mode, "' == 'real'"])
    is_virtual = PythonExpression(["'", mode, "' != 'real'"])
    robot_host = PythonExpression(["'", LaunchConfiguration("host"), "' if '", mode, "' == 'real' else '127.0.0.1'"])

    emulator_cleanup = ExecuteProcess(
        cmd=["bash", "-c", "docker rm -f dsr01_emulator 2>/dev/null || true"],
        condition=IfCondition(is_virtual), output="log",
    )
    run_emulator = Node(
        package="dsr_bringup2", executable="run_emulator", namespace="dsr01",
        parameters=[{"name": "dsr01"}, {"host": robot_host}, {"port": LaunchConfiguration("port")},
                    {"mode": mode}, {"model": "m0609"}, {"gripper": "none"}, {"mobile": "none"}],
        condition=IfCondition(is_virtual), output="screen",
    )
    start_emulator = RegisterEventHandler(OnProcessExit(target_action=emulator_cleanup, on_exit=[run_emulator]))

    robot_description = ParameterValue(Command([
        FindExecutable(name="xacro"), " ", os.path.join(share, "urdf", "cafe_robot.urdf.xacro"),
        " host:=", robot_host, " port:=", LaunchConfiguration("port"),
        " rt_host:=", LaunchConfiguration("rt_host"), " mode:=", mode,
        " model:=m0609 update_rate:=100",
    ]), value_type=str)

    control_node = Node(
        package="controller_manager", executable="ros2_control_node", namespace="dsr01",
        parameters=[{"robot_description": robot_description}, {"update_rate": 100},
                    PathJoinSubstitution([FindPackageShare("dsr_controller2"), "config", "dsr_controller2.yaml"])],
        remappings=[("robot_description", "/robot_description")], output="both",
    )
    joint_state_broadcaster = Node(
        package="controller_manager", executable="spawner", namespace="dsr01",
        arguments=["joint_state_broadcaster", "-c", "controller_manager"],
    )
    dsr_controller = Node(
        package="controller_manager", executable="spawner", namespace="dsr01",
        arguments=["dsr_controller2", "-c", "controller_manager"],
    )
    start_dsr_controller = RegisterEventHandler(
        OnProcessExit(target_action=joint_state_broadcaster, on_exit=[dsr_controller]))

    gripper_virtual = Node(
        package="m0609_rg2_bringup", executable="gripper_virtual_node.py", name="gripper_virtual_node",
        condition=IfCondition(is_virtual), output="screen",
    )
    gripper_real = Node(
        package="onrobot_rg_control", executable="OnRobotRGControllerServer", name="OnRobotRGControllerServer",
        parameters=[{"/onrobot/control": "modbus", "/onrobot/ip": "192.168.1.1", "/onrobot/port": 502,
                     "/onrobot/changer_addr": 65, "/onrobot/gripper": "rg2", "/onrobot/offset": 5,
                     "/onrobot/force": ParameterValue(LaunchConfiguration("gripper_force"), value_type=int)}],
        remappings=[("/joint_states", "/onrobot_joint_states")],
        condition=IfCondition(is_real), output="screen",
    )
    gripper_states = Node(
        package="m0609_rg2_bringup", executable="gripper_joint_state_publisher.py",
        name="gripper_joint_state_publisher", output="screen",
    )

    joint_state_publisher = Node(
        package="joint_state_publisher", executable="joint_state_publisher", name="joint_state_publisher",
        parameters=[{"source_list": ["/dsr01/joint_states", "/gripper_joint_states"], "rate": 100}],
    )
    robot_state_publisher = Node(
        package="robot_state_publisher", executable="robot_state_publisher", name="robot_state_publisher",
        parameters=[{"robot_description": robot_description, "publish_frequency": 100.0}], output="both",
    )

    realsense = Node(
        package="realsense2_camera", executable="realsense2_camera_node", namespace="/", name="camera",
        parameters=[{
            "enable_color": True, "enable_depth": True,
            "depth_module.depth_profile": "640x480x15", "rgb_camera.color_profile": "640x480x15",
            "align_depth.enable": True, "enable_rgbd": False, "enable_sync": True,
            "pointcloud.enable": ParameterValue(LaunchConfiguration("pointcloud"), value_type=bool),
            "pointcloud.stream_filter": 2, "pointcloud.ordered_pc": False,
            "pointcloud.allow_no_texture_points": False,
            "enable_accel": False, "enable_gyro": False, "initial_reset": True,
        }],
        condition=IfCondition(LaunchConfiguration("camera")), output="screen",
    )

    use_octomap = PythonExpression([
        "'", LaunchConfiguration("camera"), "' == 'true' and '", LaunchConfiguration("octomap"), "' == 'true'"
    ])
    octomap = Node(
        package="cafe_octomap", executable="octomap_node", name="cafe_octomap",
        parameters=[{
            "resolution": 0.02,
            "frame_id": "base_link",
            "sensor_frame": "camera_color_optical_frame",
            "cloud_topic": "/vision/obstacle_cloud",
            "excluded_topic": "/vision/excluded_cloud",
            "max_range": 1.5,
            "exclude_padding_m": 0.025,
            "obstacle_min_z": 0.115,
            "vis_min_z": 0.0,
            "vis_max_z": 0.5,
        }],
        condition=IfCondition(use_octomap), output="screen",
    )

    rviz = Node(
        package="rviz2", executable="rviz2", name="rviz2", output="log",
        arguments=["-d", os.path.join(share, "rviz", "cafe.rviz")],
        condition=IfCondition(LaunchConfiguration("rviz")),
    )

    return LaunchDescription(args + [
        emulator_cleanup, start_emulator,
        control_node, joint_state_broadcaster, start_dsr_controller,
        gripper_virtual, gripper_real, gripper_states,
        joint_state_publisher, robot_state_publisher,
        realsense, octomap, rviz,
    ])
