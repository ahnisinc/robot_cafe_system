import threading

from cafe_interfaces.srv import CheckObstacle, DetectCup, MoveCartesian, MoveNamedPose, SetDigitalOutput, StopProcess
from onrobot_rg_msgs.srv import SetCommand
from sensor_msgs.msg import JointState
from std_srvs.srv import Trigger

from .grip_check import check_grip, rg2_width_mm, wait_settled


def call_service(client, request, timeout):
    """작업 스레드에서 쓰는 동기 서비스 호출. timeout=None이면 응답까지 기다린다."""

    if not client.wait_for_service(timeout_sec=2.0):
        raise RuntimeError(f"{client.srv_name} not available")

    done = threading.Event()
    future = client.call_async(request)
    future.add_done_callback(lambda _: done.set())

    if not done.wait(timeout):
        raise RuntimeError(f"{client.srv_name} timed out")

    return future.result()


class RobotClient:
    """ProcessRunner의 robot: robot_control 서비스로 전달한다."""

    def __init__(self, node, cb_group):

        self._move = node.create_client(
            MoveNamedPose, "/robot_control/move_named_pose", callback_group=cb_group)
        self._move_cartesian = node.create_client(
            MoveCartesian, "/robot_control/move_cartesian", callback_group=cb_group)
        self._pause = node.create_client(
            Trigger, "/robot_control/pause", callback_group=cb_group)
        self._resume = node.create_client(
            Trigger, "/robot_control/resume", callback_group=cb_group)
        self._stop = node.create_client(
            StopProcess, "/robot_control/stop_process", callback_group=cb_group)
        self._clear_stop = node.create_client(
            Trigger, "/robot_control/clear_stop", callback_group=cb_group)

    def move_to_pose(self, name, velocity, acceleration):

        request = MoveNamedPose.Request(
            pose_name=name,
            motion_type="",
            velocity=float(velocity),
            acceleration=float(acceleration),
        )

        result = call_service(self._move, request, None)

        if not result.success:
            raise RuntimeError(result.message)

    def check_cartesian(self, pose):

        request = MoveCartesian.Request(pose=[float(v) for v in pose], check_only=True)
        self._check(call_service(self._move_cartesian, request, 5.0))

    def move_cartesian(self, pose, velocity, acceleration):

        request = MoveCartesian.Request(
            pose=[float(v) for v in pose],
            velocity=float(velocity),
            acceleration=float(acceleration),
        )

        self._check(call_service(self._move_cartesian, request, None))

    def pause(self):
        self._check(call_service(self._pause, Trigger.Request(), 5.0))

    def resume(self):
        self._check(call_service(self._resume, Trigger.Request(), 5.0))

    def stop(self):
        self._check(call_service(self._stop, StopProcess.Request(emergency=True), 5.0))

    def clear_stop(self):
        self._check(call_service(self._clear_stop, Trigger.Request(), 5.0))

    @staticmethod
    def _check(result):
        if not result.success:
            raise RuntimeError(result.message)


class IOClient:
    """ProcessRunner의 io: DO는 robot_driver, 그리퍼는 OnRobot 서비스로 보낸다.

    min_grip_width_mm 가 있으면 닫은 뒤 폭이 그보다 좁을 때(컵 놓침) 예외를 낸다.
    """

    GRIPPER_COMMANDS = {"open": "o", "close": "c"}
    FINGER_JOINT = "rg2_finger_joint"

    def __init__(self, node, cb_group, channels, min_grip_width_mm=None,
                 state_topic="/gripper_joint_states"):

        self.channels = channels
        self.min_grip_width_mm = min_grip_width_mm
        self._logger = node.get_logger()
        self._finger = None
        self._output = node.create_client(
            SetDigitalOutput, "/robot_driver/set_digital_output", callback_group=cb_group)
        self._gripper = node.create_client(
            SetCommand, "/onrobot/sendCommand", callback_group=cb_group)
        node.create_subscription(JointState, state_topic, self._cb_finger, 10)

    def _cb_finger(self, msg):

        if self.FINGER_JOINT in msg.name:
            self._finger = msg.position[msg.name.index(self.FINGER_JOINT)]

    def set_output(self, name, value):

        request = SetDigitalOutput.Request(channel=int(self.channels[name]), value=bool(value))
        result = call_service(self._output, request, 5.0)

        if not result.success:
            raise RuntimeError(result.message)

    def set_gripper(self, command):

        if command not in self.GRIPPER_COMMANDS:
            raise ValueError(f"Unknown gripper command: {command}")

        self._finger = None
        request = SetCommand.Request(command=self.GRIPPER_COMMANDS[command])
        result = call_service(self._gripper, request, 10.0)

        if not result.success:
            raise RuntimeError(f"gripper {command} failed: {result.message}")

        width = wait_settled(lambda: None if self._finger is None else rg2_width_mm(self._finger))

        if command == "close" and self.min_grip_width_mm:
            check_grip(width, self.min_grip_width_mm)
            self._logger.info(f"그리퍼 닫힘: 폭 {width:.1f} mm")


class VisionClient:
    """CupPicker의 vision: cafe_vision 노드의 /vision/detect_cup 서비스를 부른다."""

    FIELDS = ("found", "color", "state", "position", "yaw", "rim_direction", "confidence", "message")

    def __init__(self, node, cb_group):

        self._detect = node.create_client(
            DetectCup, "/vision/detect_cup", callback_group=cb_group)

    def detect_cup(self, color=""):

        result = call_service(self._detect, DetectCup.Request(color=color), 10.0)
        response = {name: getattr(result, name) for name in self.FIELDS}
        response["position"] = [float(v) for v in response["position"]]
        return response


class ObstacleClient:
    """cafe_octomap 의 /octomap/check_obstacle 서비스로 경로 장애물을 확인한다.

    시뮬레이션(mock) 등 OctoMap 노드가 떠 있지 않은 환경에서는 검사를 건너뛴다.
    """

    def __init__(self, node, cb_group):

        self._check = node.create_client(
            CheckObstacle, "/octomap/check_obstacle", callback_group=cb_group)
        self._logger = node.get_logger()

    def check_free(self, position_mm, radius_mm=35.0):

        if not self._check.wait_for_service(timeout_sec=0.2):
            return

        request = CheckObstacle.Request(
            position=[float(v) for v in position_mm[:3]],
            radius_mm=float(radius_mm),
        )
        result = call_service(self._check, request, 3.0)
        if result.occupied:
            raise RuntimeError(f"경로에 OctoMap 장애물이 감지되었습니다: {result.message}")
