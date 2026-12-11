from __future__ import annotations

import threading
import time


class DoosanAdapter:
    '''
    Adapter for Doosan DSR_ROBOT2.

    Only this module should directly depend on
    the concrete Doosan Python API.
    '''

    def __init__(
        self,
        node,
        robot_name,
        robot_model,
    ):
        self.node = node
        self.robot_name = robot_name
        self.robot_model = robot_model

        self.stop_event = threading.Event()

        try:
            # DSR_ROBOT2 reads these at import time to create
            # its ROS2 clients/publishers, so they must be set
            # on DR_init before the import happens.
            import DR_init

            # NOTE: these are set via setattr(), not dotted
            # assignment. Inside a class body, an attribute name
            # starting with "__" (like __dsr__id) is name-mangled
            # by Python even when the target is an external module,
            # which would silently set the wrong attribute on
            # DR_init and leave __dsr__node as None for DSR_ROBOT2.
            setattr(DR_init, "__dsr__id", robot_name)
            setattr(DR_init, "__dsr__model", robot_model)
            import rclpy

            self.dsr_node = rclpy.create_node(
                "robot_driver_dsr",
                namespace=robot_name,
            )
            setattr(DR_init, "__dsr__node", self.dsr_node)

            import DSR_ROBOT2 as dsr

            self.dsr = dsr
            self.available = True

        except Exception as exc:

            self.dsr = None
            self.available = False

            self.node.get_logger().warning(
                f"DSR_ROBOT2 is not available ({exc}). "
                "Driver is in interface-only mode."
            )

    def _require_api(self):

        if not self.available:
            raise RuntimeError(
                "DSR_ROBOT2 is not available"
            )

    # ------------------------------------------------
    # State
    # ------------------------------------------------

    def get_robot_state(self):

        self._require_api()

        return self.dsr.get_robot_state()

    def get_robot_mode(self):

        self._require_api()

        return self.dsr.get_robot_mode()

    def get_robot_system(self):

        self._require_api()

        return self.dsr.get_robot_system()

    def get_current_pose(self):

        self._require_api()

        return self.dsr.get_current_pose()

    def get_current_joint(self):

        self._require_api()

        return self.dsr.get_current_posj()

    def get_last_alarm(self):

        self._require_api()

        return self.dsr.get_last_alarm()

    # ------------------------------------------------
    # Motion
    # ------------------------------------------------

    def move_joint(
        self,
        joints,
        velocity,
        acceleration,
    ):

        self._require_api()

        self._raise_if_stopped()
        ret = self.dsr.amovej(
            joints,
            vel=velocity,
            acc=acceleration,
        )
        if ret is not None and ret != 0:
            raise RuntimeError(f"amovej failed (ret={ret}, joints={joints})")
        self._wait_motion()

    def move_line(
        self,
        pose,
        velocity,
        acceleration,
    ):

        self._require_api()

        self._raise_if_stopped()
        ret = self.dsr.amovel(
            pose,
            vel=[velocity, velocity],
            acc=[acceleration, acceleration],
        )
        if ret is not None and ret != 0:
            raise RuntimeError(f"amovel failed (ret={ret}, pose={pose})")
        self._wait_motion()

    def _raise_if_stopped(self):

        if self.stop_event.is_set():
            raise RuntimeError("stopped")

    def clear_stop(self):

        self.stop_event.clear()

    def _wait_motion(self, tick=0.1):

        stop_deadline = None

        while True:
            status = self.dsr.check_motion()

            if status == -1:
                raise RuntimeError("check_motion failed")

            if status == 0:
                break

            if self.stop_event.is_set():
                if stop_deadline is None:
                    stop_deadline = time.monotonic() + 3.0
                elif time.monotonic() > stop_deadline:
                    break

            time.sleep(tick)

        if self.stop_event.is_set():
            raise RuntimeError("stopped")

    def move_home(self):

        self._require_api()

        return self.dsr.move_home()

    def move_stop(
        self,
        stop_mode=1,
    ):

        self._require_api()

        return self.dsr.move_stop(
            stop_mode
        )

    # ------------------------------------------------
    # TCP / Tool
    # ------------------------------------------------

    # TCP·로봇 모드는 컨트롤러 서비스를 직접 부른다. DSR_ROBOT2 함수는 서비스 발견을 기다리지 않아
    # 노드를 만든 직후(드라이버 시작 시)에 부르면 요청이 사라질 수 있다.
    def _call(self, srv_type, name, request, timeout=5.0):

        self._require_api()

        import rclpy

        client = self.dsr_node.create_client(srv_type, f"dsr_controller2/{name}")
        try:
            if not client.wait_for_service(timeout_sec=timeout):
                raise RuntimeError(f"{client.srv_name} not available")
            future = client.call_async(request)
            rclpy.spin_until_future_complete(self.dsr_node, future, timeout_sec=timeout)
            if not future.done():
                raise RuntimeError(f"{client.srv_name} timed out")
            return future.result()
        finally:
            self.dsr_node.destroy_client(client)

    def get_tcp(self):

        from dsr_msgs2.srv import GetCurrentTcp

        return self._call(GetCurrentTcp, "tcp/get_current_tcp", GetCurrentTcp.Request()).info

    def set_tcp(self, tcp_name):

        from dsr_msgs2.srv import SetCurrentTcp

        return self._call(SetCurrentTcp, "tcp/set_current_tcp", SetCurrentTcp.Request(name=tcp_name)).success

    def add_tcp(self, tcp_name, offset):

        from dsr_msgs2.srv import ConfigCreateTcp

        request = ConfigCreateTcp.Request(name=tcp_name, pos=[float(v) for v in offset])
        return self._call(ConfigCreateTcp, "tcp/config_create_tcp", request).success

    def set_robot_mode(self, manual):
        """TCP 등록·변경은 수동 모드에서만 된다 (컨트롤러 제약). 0 = 수동, 1 = 자동."""

        from dsr_msgs2.srv import SetRobotMode

        request = SetRobotMode.Request(robot_mode=0 if manual else 1)
        return self._call(SetRobotMode, "system/set_robot_mode", request).success

    def set_tool(
        self,
        tool_name,
    ):

        self._require_api()

        return self.dsr.set_tool(tool_name)

    # ------------------------------------------------
    # I/O
    # ------------------------------------------------

    def set_output(
        self,
        channel,
        value,
    ):

        self._require_api()
        
        return self.dsr.set_digital_output(
            channel,
            self.dsr.ON if value else self.dsr.OFF,
        )

    def get_input(
        self,
        channel,
    ):

        self._require_api()

        return self.dsr.get_digital_input(
            channel
        )
