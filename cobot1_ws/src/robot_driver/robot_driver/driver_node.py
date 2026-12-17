import rclpy
import yaml
from rclpy.node import Node
from rclpy.action import ActionServer, CancelResponse, GoalResponse
import threading

from rclpy.executors import MultiThreadedExecutor, SingleThreadedExecutor

from cafe_interfaces.action import MoveJoint, MoveHome, MoveLine
from cafe_interfaces.srv import SetDigitalOutput

from .driver_control import DriverControlNode
from .robot_driver import RobotDriver


class DriverNode(Node):

    def __init__(self):

        super().__init__("robot_driver")

        self.declare_parameter(
            "robot_name",
            "dsr01",
        )

        self.declare_parameter(
            "robot_model",
            "m0609",
        )

        robot_name = self.get_parameter("robot_name").get_parameter_value().string_value
        robot_model = self.get_parameter("robot_model").get_parameter_value().string_value

        self.driver = RobotDriver(
            self,
            robot_name,
            robot_model,
        )

        self.get_logger().info("Robot Driver initialized")

        self.declare_parameter("tools_file", "")
        tools_file = self.get_parameter("tools_file").get_parameter_value().string_value
        if tools_file:
            with open(tools_file, "r", encoding="utf-8") as file:
                tcp = yaml.safe_load(file)["tcp"]
            self.get_logger().info(f"TCP: {self.driver.apply_tcp(tcp)} ({tools_file})")

        self._move_joint_server = ActionServer(
            self,
            MoveJoint,
            "/robot_driver/move_joint",
            execute_callback=self.execute_move_joint,
            goal_callback=self._accept_goal,
            cancel_callback=self._accept_cancel,
        )

        self._move_home_server = ActionServer(
            self,
            MoveHome,
            "/robot_driver/move_home",
            execute_callback=self.execute_move_home,
            goal_callback=self._accept_goal,
            cancel_callback=self._accept_cancel,
        )

        self._move_line_server = ActionServer(
            self,
            MoveLine,
            "/robot_driver/move_line",
            execute_callback=self.execute_move_line,
            goal_callback=self._accept_goal,
            cancel_callback=self._accept_cancel,
        )

        self._set_output_srv = self.create_service(
            SetDigitalOutput,
            "/robot_driver/set_digital_output",
            self.cb_set_digital_output,
        )

        self.get_logger().info("Robot driver actions ready")
        self.get_logger().info("  /robot_driver/move_joint")
        self.get_logger().info("  /robot_driver/move_home")
        self.get_logger().info("  /robot_driver/move_line")

    def cb_set_digital_output(self, request, response):

        try:
            self.driver.set_output(request.channel, request.value)
            response.success = True
            response.message = "OK"

        except Exception as exc:
            response.success = False
            response.message = str(exc)

        return response

    def _accept_goal(self, goal_request):
        return GoalResponse.ACCEPT

    def _accept_cancel(self, goal_handle):
        return CancelResponse.ACCEPT

    def execute_move_joint(self, goal_handle):

        goal = goal_handle.request
        result = MoveJoint.Result()

        try:
            self.driver.move_joint(
                list(goal.position),
                goal.velocity,
                goal.acceleration,
            )

            goal_handle.succeed()

            result.success = True
            result.error_code = 0
            result.message = "OK"

        except Exception as exc:
            goal_handle.abort()

            result.success = False
            result.error_code = -1
            result.message = str(exc)

        return result

    def execute_move_home(self, goal_handle):

        result = MoveHome.Result()

        try:
            self.driver.move_home()

            goal_handle.succeed()

            result.success = True
            result.error_code = 0
            result.message = "OK"

        except Exception as exc:
            goal_handle.abort()

            result.success = False
            result.error_code = -1
            result.message = str(exc)

        return result

    def execute_move_line(self, goal_handle):

        goal = goal_handle.request
        result = MoveLine.Result()

        try:
            self.driver.move_line(
                list(goal.position),
                goal.linear_velocity,
                goal.linear_acceleration,
            )

            goal_handle.succeed()

            result.success = True
            result.error_code = 0
            result.message = "OK"

        except Exception as exc:
            goal_handle.abort()

            result.success = False
            result.error_code = -1
            result.message = str(exc)

        return result


def main(args=None):

    rclpy.init(args=args)

    node = DriverNode()

    executor = SingleThreadedExecutor()
    executor.add_node(node)

    control_node = DriverControlNode(
        node.get_parameter("robot_name").get_parameter_value().string_value,
        node.driver.stop_event,
    )
    control_executor = MultiThreadedExecutor(num_threads=4)
    control_executor.add_node(control_node)
    threading.Thread(target=control_executor.spin, daemon=True).start()

    try:
        executor.spin()

    except KeyboardInterrupt:
        pass

    finally:
        control_executor.shutdown()
        control_node.destroy_node()
        node.destroy_node()
        rclpy.shutdown()
