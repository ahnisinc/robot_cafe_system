"""/vision/detect_cup 서비스: 손목 카메라로 컵을 찾아 로봇 base 기준 집는 점을 돌려준다.

- mock 모드 (mock_file 지정): 카메라, 모델, TF 없이 yaml 값을 그대로 돌려준다 (시뮬레이션).
- 실제 모드: 카메라는 압축 토픽(color: compressed, depth: compressedDepth)으로 받는다.
  YOLO seg(색) → 요청 색 중 신뢰도 최고 후보 → 마스크 점구름으로 자세·집는 점 → TF(base→link_6) · X(link_6→카메라).
"""

import os
import threading
import time

import rclpy
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.time import Time

from cafe_interfaces.srv import DetectCup

from .detection import build_response, decode_compressed_depth, load_mock, mock_response, not_found, pick_candidate
from .geometry import tf_to_matrix
from .obstacle import build_obstacle_and_excluded_clouds, normalize_compressed_topic

FRAME_TIMEOUT = 1.0


class VisionNode(Node):

    def __init__(self):

        super().__init__("cafe_vision")

        params = {
            "mock_file": "",
            "model_path": "",
            "extrinsics_file": "",
            "confidence_threshold": 0.5,
            "color_topic": "/camera/color/image_raw/compressed",
            "depth_topic": "/camera/aligned_depth_to_color/image_raw/compressedDepth",
            "info_topic": "/camera/color/camera_info",
            "base_frame": "base_link",
            "flange_frame": "link_6",
            "obstacle_topic": "/vision/obstacle_cloud",
            "excluded_topic": "/vision/excluded_cloud",
            "obstacle_rate_hz": 2.0,
            "obstacle_step": 4,
            "exclude_dilate_px": 12,
        }
        for name, default in params.items():
            self.declare_parameter(name, default)
        self.p = {name: self.get_parameter(name).value for name in params}

        for key, kind in (("color_topic", "color"), ("depth_topic", "depth")):
            normalized = normalize_compressed_topic(self.p[key], kind)
            if normalized != self.p[key]:
                self.get_logger().warn(f"{key} raw 토픽 '{self.p[key]}' → 압축 토픽 '{normalized}' 로 전환")
                self.p[key] = normalized

        group = ReentrantCallbackGroup()
        self.create_service(DetectCup, "/vision/detect_cup", self.cb_detect, callback_group=group)

        if self.p["mock_file"]:
            self.mock = load_mock(self.p["mock_file"])
            self.get_logger().info(f"mock 모드: {self.p['mock_file']}")
            return

        self.mock = None
        self._setup_camera(group)

    def _setup_camera(self, group):

        from cv_bridge import CvBridge
        from geometry_msgs.msg import PoseStamped
        from sensor_msgs.msg import CameraInfo, CompressedImage, PointCloud2
        from tf2_ros import Buffer, TransformListener

        from .detector import YoloCupDetector
        from .hand_eye import load_extrinsics

        for key in ("model_path", "extrinsics_file"):
            if not os.path.isfile(self.p[key]):
                raise RuntimeError(
                    f"{key} 파일이 없습니다: '{self.p[key]}' "
                    "(cobot1_ws/src/cafe_vision/README.md 의 학습/캘리브레이션 절 참고)"
                )

        self.detector = YoloCupDetector(self.p["model_path"])
        self._det_lock = threading.Lock()
        self.X = load_extrinsics(self.p["extrinsics_file"])
        self.bridge = CvBridge()
        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)

        self.color = self.depth = self.K = None
        self.color_time = 0.0
        self._last_obstacle_frame_time = 0.0

        self.create_subscription(CompressedImage, self.p["color_topic"], self.cb_color, 10, callback_group=group)
        self.create_subscription(CompressedImage, self.p["depth_topic"], self.cb_depth, 10, callback_group=group)
        self.create_subscription(CameraInfo, self.p["info_topic"], self.cb_info, 10, callback_group=group)

        from rclpy.qos import DurabilityPolicy, QoSProfile
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.cloud_pub = self.create_publisher(PointCloud2, "/vision/cup_cloud", latched)
        self.pick_pub = self.create_publisher(PoseStamped, "/vision/cup_pick", latched)
        self.obstacle_pub = self.create_publisher(PointCloud2, self.p["obstacle_topic"], 1)
        self.excluded_pub = self.create_publisher(PointCloud2, self.p["excluded_topic"], 1)

        rate_hz = float(self.p["obstacle_rate_hz"])
        if rate_hz > 0.0:
            self.create_timer(1.0 / rate_hz, self._cb_obstacle_timer, callback_group=group)

        self.get_logger().info(
            f"실제 모드: model={self.p['model_path']}, "
            f"color={self.p['color_topic']}, depth={self.p['depth_topic']}"
        )

    def cb_color(self, msg):
        self.color = self.bridge.compressed_imgmsg_to_cv2(msg, "bgr8")
        self.color_time = time.monotonic()

    def cb_depth(self, msg):
        self.depth = decode_compressed_depth(msg.format, msg.data)

    def cb_info(self, msg):
        self.K = (msg.k[0], msg.k[4], msg.k[2], msg.k[5])

    def cb_detect(self, request, response):

        if self.mock is not None:
            result = mock_response(self.mock, request.color)
        else:
            result = self._detect(request.color)

        for key, value in result.items():
            setattr(response, key, value)

        self.get_logger().info(f"detect_cup: {result['message']}")
        return response

    def _detect(self, color=""):

        requested = time.monotonic()
        while self.color_time <= requested:
            if time.monotonic() - requested > FRAME_TIMEOUT:
                return not_found("카메라 영상이 들어오지 않습니다")
            time.sleep(0.02)

        if self.depth is None or self.K is None:
            return not_found("깊이 영상 또는 camera_info가 없습니다")

        try:
            tf = self.tf_buffer.lookup_transform(self.p["base_frame"], self.p["flange_frame"], Time())
        except Exception as exc:
            return not_found(f"TF 조회 실패: {exc}")

        t, q = tf.transform.translation, tf.transform.rotation
        T_base_cam = tf_to_matrix([t.x, t.y, t.z], [q.x, q.y, q.z, q.w]) @ self.X

        color_frame = self.color
        depth_frame = self.depth
        K = self.K
        with self._det_lock:
            candidates = self.detector.detect(color_frame)

        self._publish_obstacle_clouds(depth_frame, candidates, K, T_base_cam)

        candidate = pick_candidate(candidates, color, self.p["confidence_threshold"])
        if candidate is None:
            return not_found(f"{color} 컵이 보이지 않습니다" if color else "컵을 찾지 못했습니다")

        result, cloud = build_response(candidate, depth_frame, K, T_base_cam)
        if result["found"]:
            self._publish_pick(result, cloud)
        return result

    def _cb_obstacle_timer(self):
        """주기적으로 YOLO-seg 마스크를 제외한 장애물 점구름을 OctoMap 에 발행한다."""

        if self.color is None or self.depth is None or self.K is None:
            return
        if self.color_time <= self._last_obstacle_frame_time:
            return

        try:
            tf = self.tf_buffer.lookup_transform(self.p["base_frame"], self.p["flange_frame"], Time())
        except Exception:
            return

        color_frame = self.color
        depth_frame = self.depth
        K = self.K
        self._last_obstacle_frame_time = self.color_time

        t, q = tf.transform.translation, tf.transform.rotation
        T_base_cam = tf_to_matrix([t.x, t.y, t.z], [q.x, q.y, q.z, q.w]) @ self.X

        if not self._det_lock.acquire(blocking=False):
            return
        try:
            candidates = self.detector.detect(color_frame)
        finally:
            self._det_lock.release()

        self._publish_obstacle_clouds(depth_frame, candidates, K, T_base_cam)

    def _publish_obstacle_clouds(self, depth_mm, candidates, K, T_base_cam):
        """YOLO-seg 객체 제외 장애물 점구름과 제외 대상 점구름을 base_link(m) 로 발행."""

        from sensor_msgs_py import point_cloud2
        from std_msgs.msg import Header

        obstacle_mm, excluded_mm = build_obstacle_and_excluded_clouds(
            depth_mm,
            candidates,
            K,
            T_base_cam,
            step=int(self.p["obstacle_step"]),
            dilate_px=int(self.p["exclude_dilate_px"]),
        )
        header = Header(frame_id=self.p["base_frame"], stamp=self.get_clock().now().to_msg())
        self.obstacle_pub.publish(point_cloud2.create_cloud_xyz32(header, (obstacle_mm / 1000.0).tolist()))
        self.excluded_pub.publish(point_cloud2.create_cloud_xyz32(header, (excluded_mm / 1000.0).tolist()))

    def _publish_pick(self, result, cloud):
        """컵 점구름과 집는 점을 RViz 용으로 발행 (mm → m)."""

        from geometry_msgs.msg import PoseStamped
        from scipy.spatial.transform import Rotation
        from sensor_msgs_py import point_cloud2
        from std_msgs.msg import Header

        header = Header(frame_id=self.p["base_frame"], stamp=self.get_clock().now().to_msg())
        self.cloud_pub.publish(point_cloud2.create_cloud_xyz32(header, (cloud / 1000.0).tolist()))

        pose = PoseStamped(header=header)
        p = pose.pose.position
        p.x, p.y, p.z = (float(v) / 1000.0 for v in result["position"])
        q = pose.pose.orientation
        q.x, q.y, q.z, q.w = Rotation.from_euler("z", result["yaw"], degrees=True).as_quat()
        self.pick_pub.publish(pose)


def main(args=None):

    rclpy.init(args=args)
    node = VisionNode()
    executor = MultiThreadedExecutor()
    executor.add_node(node)

    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
