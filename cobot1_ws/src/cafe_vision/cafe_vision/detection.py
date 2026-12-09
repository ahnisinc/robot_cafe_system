"""탐지 후보 → DetectCup 응답 변환 (ROS 없이 테스트 가능).

후보(candidate) dict: state, conf, box(x1, y1, x2, y2), rim_px(u, v), bottom_px(u, v)
응답 dict 키는 DetectCup.srv 응답 필드와 같다.
"""

import cv2
import numpy as np
import yaml

from .geometry import deproject, pick_target, top_depth, transform_point
from .point_cloud import cup_points, mask_points, principal_axis_xy, table_height


def not_found(message):

    return {
        "found": False,
        "color": "",
        "state": "",
        "position": [0.0, 0.0, 0.0],
        "yaw": 0.0,
        "rim_direction": 0.0,
        "confidence": 0.0,
        "message": message,
    }


MIN_CUP_POINTS = 50
NO_CLOUD = np.empty((0, 3))


def build_response(candidate, depth_mm, K, T_base_cam):
    """후보 하나를 base 기준 집는 점으로 바꾼다. K = (fx, fy, cx, cy).

    컵 영역 점구름으로 집는 점(중심, 맨 위 높이)과 누운 컵 축을 구한다. (응답 dict, 컵 점 (N, 3) mm) 를 돌려준다.
    """

    if candidate is None:
        return not_found("컵을 찾지 못했습니다"), NO_CLOUD

    state, box = candidate["state"], candidate["box"]

    if state == "lying" and (0.0, 0.0) in (tuple(candidate["rim_px"]), tuple(candidate["bottom_px"])):
        return not_found("누운 컵의 키포인트를 확신할 수 없습니다"), NO_CLOUD

    mask = np.zeros(depth_mm.shape, bool)
    x1, y1, x2, y2 = (int(round(v)) for v in box)
    mask[max(y1, 0):y2, max(x1, 0):x2] = True
    points = mask_points(depth_mm, mask, K, T_base_cam)
    table_z = table_height(depth_mm, mask, K, T_base_cam)
    if table_z is None and len(points):
        table_z = float(np.percentile(points[:, 2], 5))

    cup = cup_points(points, table_z) if table_z is not None else NO_CLOUD
    if len(cup) < MIN_CUP_POINTS:
        return not_found("컵 점구름이 부족합니다"), NO_CLOUD

    center = np.array([cup[:, 0].mean(), cup[:, 1].mean(), np.percentile(cup[:, 2], 95)])
    rim = bottom = center

    if state == "lying":
        z = top_depth(depth_mm, box)
        if z is None:
            return not_found("컵 깊이를 읽지 못했습니다"), NO_CLOUD

        rim_xy, bottom_xy = (
            transform_point(T_base_cam, deproject(u, v, z, *K))[:2]
            for u, v in (candidate["rim_px"], candidate["bottom_px"])
        )
        axis = principal_axis_xy(cup)
        if np.dot(axis, rim_xy - bottom_xy) < 0:
            axis = -axis
        step = np.append(axis, 0.0) * 10.0
        rim, bottom = center + step, center - step

    position, yaw, rim_direction = pick_target(state, center, rim, bottom)

    response = {
        "found": True,
        "state": candidate["state"],
        "position": position,
        "yaw": float(yaw),
        "rim_direction": float(rim_direction),
        "confidence": float(candidate["conf"]),
        "message": f"{candidate['state']} ({candidate['conf']:.2f})",
    }

    return response, cup


def decode_compressed_depth(fmt, data):
    """compressedDepth 토픽(16UC1, png) → uint16 깊이(mm). 앞 12바이트는 ConfigHeader라 건너뛴다."""

    if not fmt.startswith("16UC1") or "png" not in fmt:
        raise ValueError(f"지원하지 않는 compressedDepth 형식: '{fmt}' (16UC1 png만 지원)")

    return cv2.imdecode(np.frombuffer(bytes(data)[12:], np.uint8), cv2.IMREAD_UNCHANGED)


def mock_response(mock, color):
    """mock 응답. mock 에 color 가 없으면 어떤 색 요청에도 그 색으로 답하고, 있으면 다른 색 요청엔 못 찾음."""

    if color and mock.get("color") and mock["color"] != color:
        return not_found(f"mock: {color} 컵 없음 (mock 은 {mock['color']})")

    return {**mock, "color": color or mock.get("color", "")}


def load_mock(path):
    """mock 응답 yaml을 읽는다 (시뮬레이션, 테스트용)."""

    with open(path, "r", encoding="utf-8") as file:
        return yaml.safe_load(file)
