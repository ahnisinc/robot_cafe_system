from .doosan_adapter import DoosanAdapter


class RobotDriver:
    """
    Project-level Robot API.

    Doosan API details are intentionally hidden
    behind DoosanAdapter.
    """

    def __init__(
        self,
        node,
        robot_name="dsr01",
        robot_model="m0609",
    ):

        self.adapter = DoosanAdapter(
            node,
            robot_name,
            robot_model,
        )

    def get_state(self):
        return self.adapter.get_robot_state()

    def get_mode(self):
        return self.adapter.get_robot_mode()

    def get_system(self):
        return self.adapter.get_robot_system()

    def get_pose(self):
        return self.adapter.get_current_pose()

    def get_joint_position(self):
        return self.adapter.get_current_joint()

    def get_alarm(self):
        return self.adapter.get_last_alarm()

    def move_joint(
        self,
        joints,
        velocity=30.0,
        acceleration=30.0,
    ):

        return self.adapter.move_joint(
            joints,
            velocity,
            acceleration,
        )

    def move_line(
        self,
        pose,
        velocity=100.0,
        acceleration=100.0,
    ):

        return self.adapter.move_line(
            pose,
            velocity,
            acceleration,
        )

    def move_home(self):

        return self.adapter.move_home()

    @property
    def stop_event(self):

        return self.adapter.stop_event

    def stop(
        self,
        stop_mode=1,
    ):

        return self.adapter.move_stop(stop_mode)

    def set_tcp(
        self,
        name,
    ):

        return self.adapter.set_tcp(name)

    def apply_tcp(self, tcp):
        """tools.yaml 의 tcp 가 컨트롤러에서 켜져 있게 한다. 켜진 TCP 이름을 돌려준다.

        - 이미 켜져 있으면 아무것도 하지 않는다.
        - offset 이 있으면(가상 에뮬레이터) 수동 모드로 바꿔 등록·선택한 뒤 자동 모드로 되돌린다
          (TCP 등록·변경은 수동 모드에서만 된다).
        - offset 이 없으면(실제) 컨트롤러를 바꾸지 않고 확인만 한다: 펜던트에서 설정해야 한다.
        끝내 다르면 예외: TCP 없이 움직이면 목표점이 손가락 끝이 아니라 플랜지가 된다 (약 23 cm 차이).
        """

        name = tcp["name"]
        current = self.adapter.get_tcp()

        if current != name and "offset" in tcp:
            self.adapter.set_robot_mode(manual=True)
            try:
                self.adapter.add_tcp(name, [float(v) for v in tcp["offset"]])
                self.adapter.set_tcp(name)
            finally:
                self.adapter.set_robot_mode(manual=False)
            current = self.adapter.get_tcp()

        if current != name:
            raise RuntimeError(
                f"TCP '{name}' 를 켜지 못했습니다 (지금 '{current}'). 펜던트에 이 이름의 TCP 가 등록돼 있는지 확인하세요"
            )

        return current

    def set_tool(
        self,
        name,
    ):

        return self.adapter.set_tool(name)

    def set_output(
        self,
        channel,
        value,
    ):

        return self.adapter.set_output(
            channel,
            value,
        )

    def get_input(
        self,
        channel,
    ):

        return self.adapter.get_input(channel)
