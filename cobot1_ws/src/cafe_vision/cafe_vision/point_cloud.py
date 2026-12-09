"""컵 영역 점구름 (ROS 없이 테스트 가능한 순수 함수).

깊이 영상(mm)의 픽셀을 3D 로 역투영해 base 좌표 점으로 만든다. 단위 mm.
"""

import numpy as np


def _clip_box(box, shape):

    h, w = shape
    x1, y1, x2, y2 = (int(round(v)) for v in box)
    return max(x1, 0), max(y1, 0), min(x2, w), min(y2, h)


def _to_base(u, v, z, K, T_base_cam):
    """픽셀 배열과 깊이(mm) → base 점 (N, 3). geometry.deproject + transform_point 와 같은 식."""

    fx, fy, cx, cy = K
    cam = np.column_stack([(u - cx) * z / fx, (v - cy) * z / fy, z, np.ones_like(z)])
    return (cam @ np.asarray(T_base_cam, dtype=float).T)[:, :3]


def box_points(depth_mm, box, K, T_base_cam, step=2):
    """상자 안 유효 깊이 픽셀(step 간격)의 base 점 (N, 3)."""

    x1, y1, x2, y2 = _clip_box(box, depth_mm.shape)
    v, u = np.mgrid[y1:y2:step, x1:x2:step]
    z = depth_mm[v, u].astype(float)
    valid = z > 0

    return _to_base(u[valid].astype(float), v[valid].astype(float), z[valid], K, T_base_cam)


def table_height(depth_mm, box, K, T_base_cam, ring_px=15):
    """상자를 ring_px 만큼 넓힌 테두리(상자 안쪽 제외)의 base z 중앙값. 유효 픽셀 20개 미만이면 None."""

    x1, y1, x2, y2 = _clip_box(box, depth_mm.shape)
    ox1, oy1, ox2, oy2 = _clip_box((x1 - ring_px, y1 - ring_px, x2 + ring_px, y2 + ring_px), depth_mm.shape)

    v, u = np.mgrid[oy1:oy2, ox1:ox2]
    in_box = (u >= x1) & (u < x2) & (v >= y1) & (v < y2)
    z = depth_mm[v, u].astype(float)
    ring = ~in_box & (z > 0)

    if ring.sum() < 20:
        return None

    points = _to_base(u[ring].astype(float), v[ring].astype(float), z[ring], K, T_base_cam)
    return float(np.median(points[:, 2]))


def cup_points(points, table_z, min_height=5.0):

    return points[points[:, 2] > table_z + min_height]


def principal_axis_xy(points):
    """x, y 의 첫 주축 (길이 1, 부호 무관)."""

    xy = points[:, :2] - points[:, :2].mean(axis=0)
    return np.linalg.svd(xy, full_matrices=False)[2][0]
