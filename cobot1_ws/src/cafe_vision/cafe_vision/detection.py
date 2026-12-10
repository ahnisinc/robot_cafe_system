"""탐지 후보 → DetectCup 응답 변환 (ROS 없이 테스트 가능).

후보(candidate) dict: color, conf, mask(영상 크기 bool)
응답 dict 키는 DetectCup.srv 응답 필드와 같다.
"""

import cv2
import numpy as np
import yaml

from .geometry import choose_best, pick_target
from .point_cloud import (
    LYING_TAPER_MM, classify_state, cup_points, inner_profile, mask_points, rim_axis, standing_state, table_height,
)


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


MIN_CUP_POINTS = 200
NO_CLOUD = np.empty((0, 3))


def pick_candidate(candidates, color, threshold):
    """요청 색(빈 값 = 아무 색)이고 신뢰도가 threshold 이상인 후보 중 가장 높은 것. 없으면 None."""

    return choose_best(
        [c for c in candidates if (not color or c["color"] == color) and not _touches_edge(c.get("mask"))],
        threshold,
    )


def _touches_edge(mask):
    """영상 가장자리에서 잘린 컵은 모양·위치가 틀리므로 쓰지 않는다."""

    return mask is not None and bool(mask[[0, -1]].any() or mask[:, [0, -1]].any())


def build_response(candidate, depth_mm, K, T_base_cam):
    """seg 후보 하나 → (응답 dict, 컵 점구름 (N, 3) mm). K = (fx, fy, cx, cy).

    마스크 점구름으로 자세(point_cloud.classify_state)와 집는 점(중심, 맨 위 높이)을 구한다.
    """

    if candidate is None:
        return not_found("컵을 찾지 못했습니다"), NO_CLOUD

    mask = candidate["mask"]
    points = mask_points(depth_mm, mask, K, T_base_cam)
    table_z = table_height(depth_mm, mask, K, T_base_cam)
    if table_z is None and len(points):
        table_z = float(np.percentile(points[:, 2], 5))  # 테두리가 없을 때만 (마스크가 영상 전체)

    cup = cup_points(points, table_z) if table_z is not None else NO_CLOUD
    if len(cup) < MIN_CUP_POINTS:
        return not_found("컵 점구름이 부족합니다"), NO_CLOUD

    top_z = float(np.percentile(cup[:, 2], 95))
    inner = inner_profile(depth_mm, mask, K, T_base_cam)
    cloud_state, axis, features = classify_state(cup, top_z, inner, table_z)

    # 누움 여부는 모델(겉모습)이, 바로 섬/뒤집힘은 점구름(가운데 패임)이 정한다.
    # 실물에서 모델이 위에서 본 바로 선 컵을 inverted 로 틀린 적이 있다 (2026-12-10).
    model_pose = candidate.get("pose")
    if model_pose is None:
        state = cloud_state
    elif model_pose == "lying":
        state = "lying"
    else:
        state = standing_state(top_z, inner, features)

    if state == "lying":
        axis, taper = rim_axis(cup)
        if taper < LYING_TAPER_MM:
            return not_found(f"누운 컵 입구 방향을 확신할 수 없습니다 (양 끝 폭 차이 {taper:.0f}mm)"), NO_CLOUD
    else:
        axis = None

    center = np.array([cup[:, 0].mean(), cup[:, 1].mean(), top_z])
    rim = bottom = center
    if axis is not None:
        step = np.append(axis, 0.0) * 10.0
        rim, bottom = center + step, center - step

    position, yaw, rim_direction = pick_target(state, center, rim, bottom)

    detail = f"model {model_pose} cloud {cloud_state} height {features['height']:.0f}mm taper {features['taper']:.0f}mm"
    if features.get("hollow") is not None:
        detail += f" hollow {features['hollow']:.0f}mm"
    if "valid" in features:
        detail += f" inner {features['valid']:.0%}"

    response = {
        "found": True,
        "color": candidate["color"],
        "state": state,
        "position": position,
        "yaw": float(yaw),
        "rim_direction": float(rim_direction),
        "confidence": float(candidate["conf"]),
        "message": f"{candidate['color']} {state} ({candidate['conf']:.2f}) {detail}",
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
