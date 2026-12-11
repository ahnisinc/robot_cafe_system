"""vision_pick 단계: 컵을 찾아 집고, 바로 세워 cup_station에 내려놓는다.

상태별 접근/운반 자세와 높이는 config/robot/<mode>/cup_grasp.yaml 에 있다.
이 파일은 그 값을 순서대로 이어 붙일 뿐이다.
"""

import math


def plan_pick(detection, cfg):
    """탐지 결과 → [("move", posx[6]) | ("gripper", "open"/"close")] 10단계."""

    state_cfg = cfg["states"][detection["state"]]
    lift = [0.0, 0.0, cfg["approach_height"]]

    grasp = _add(detection["position"], state_cfg["grasp_offset"])
    station = _add(cfg["station_position"], state_cfg.get("place_offset", [0.0, 0.0, 0.0]))

    approach = list(state_cfg["approach_orientation"])

    if detection["state"] == "lying":
        approach[0] += detection["yaw"]
        rim_forward = math.cos(math.radians(detection["rim_direction"] - detection["yaw"])) > 0
        carry = state_cfg["carry_orientation_rim_forward" if rim_forward else "carry_orientation_rim_backward"]
    else:
        carry = state_cfg["carry_orientation"]

    carry = list(carry)

    return [
        ("gripper", "open"),
        ("move", _add(grasp, lift) + approach),
        ("move", grasp + approach),
        ("gripper", "close"),
        ("move", _add(grasp, lift) + approach),
        ("move", _add(grasp, lift) + carry),
        ("move", _add(station, lift) + carry),
        ("move", station + carry),
        ("gripper", "open"),
        ("move", _add(station, lift) + carry),
    ]


def _add(a, b):
    return [float(x) + float(y) for x, y in zip(a, b)]


class CupPicker:

    def __init__(self, robot, io, vision, cfg, retries=3, obstacle=None):

        self.robot = robot
        self.io = io
        self.vision = vision
        self.cfg = cfg
        self.retries = retries
        self.obstacle = obstacle

    def run(self, checkpoint, report, color=""):

        velocity, acceleration = self.cfg["velocity"], self.cfg["acceleration"]

        checkpoint()
        self.robot.move_to_pose("cup_look", velocity, acceleration)

        detection = self._detect(checkpoint, color)
        report(" ".join(w for w in ("컵 탐지:", detection.get("color") or color, detection["state"]) if w))

        plan = plan_pick(detection, self.cfg)

        radius_mm = float(self.cfg.get("obstacle_radius_mm", 35.0))
        for kind, value in plan:
            if kind == "move":
                self.robot.check_cartesian(value)
                if self.obstacle is not None:
                    self.obstacle.check_free(value[:3], radius_mm=radius_mm)

        for index, (kind, value) in enumerate(plan):
            checkpoint()
            if kind == "move":
                self.robot.move_cartesian(value, velocity, acceleration)
                continue

            try:
                self.io.set_gripper(value)
            except Exception:
                if value == "close":
                    self.robot.move_cartesian(plan[index + 1][1], velocity, acceleration)
                raise

    def _detect(self, checkpoint, color):

        last = ""

        for _ in range(self.retries):
            checkpoint()
            try:
                result = self.vision.detect_cup(color)
            except Exception as exc:
                last = str(exc)
                continue

            if result["found"]:
                return result
            last = result["message"]

        raise RuntimeError(f"{color + ' ' if color else ''}컵을 찾지 못했습니다: {last}")
