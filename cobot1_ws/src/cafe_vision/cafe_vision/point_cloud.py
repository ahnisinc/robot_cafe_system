"""컵 마스크 점구름과 자세 판정 (ROS 없이 테스트 가능한 순수 함수).

깊이 영상(mm)에서 seg 마스크 픽셀을 3D 로 역투영해 base 좌표 점으로 만든다. 단위 mm.
카메라는 cup_look 에서 위에서 내려다본다.
"""

import cv2
import numpy as np

LYING_TAPER_MM = 8.0
HOLLOW_MM = 15.0
INNER_RATIO = 0.4
MIN_INNER_VALID = 0.3
MAX_LYING_HEIGHT_MM = 85.0  # 누운 컵은 입구 지름보다 높을 수 없다 (선 컵·더미는 약 90 mm 이상)


def _to_base(u, v, z, K, T_base_cam):
    """픽셀 배열과 깊이(mm) → base 점 (N, 3). geometry.deproject + transform_point 와 같은 식."""

    fx, fy, cx, cy = K
    cam = np.column_stack([(u - cx) * z / fx, (v - cy) * z / fy, z, np.ones_like(z)])
    return (cam @ np.asarray(T_base_cam, dtype=float).T)[:, :3]


def _pixels_to_base(depth_mm, select, K, T_base_cam):
    """select(bool 영상) 중 깊이가 있는 픽셀의 base 점."""

    v, u = np.nonzero(select & (depth_mm > 0))
    return _to_base(u.astype(float), v.astype(float), depth_mm[v, u].astype(float), K, T_base_cam)


def mask_points(depth_mm, mask, K, T_base_cam, step=2):
    """마스크 안 유효 깊이 픽셀(step 간격)의 base 점 (N, 3)."""

    grid = np.zeros_like(mask, dtype=bool)
    grid[::step, ::step] = True
    return _pixels_to_base(depth_mm, mask & grid, K, T_base_cam)


def table_height(depth_mm, mask, K, T_base_cam, ring_px=15):
    """마스크를 ring_px 만큼 넓힌 테두리(마스크 제외)의 base z 중앙값. 유효 픽셀 20개 미만이면 None."""

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * ring_px + 1, 2 * ring_px + 1))
    ring = cv2.dilate(mask.astype(np.uint8), kernel).astype(bool) & ~mask
    points = _pixels_to_base(depth_mm, ring, K, T_base_cam)

    if len(points) < 20:
        return None

    return float(np.median(points[:, 2]))


def cup_points(points, table_z, min_height=5.0):

    return points[points[:, 2] > table_z + min_height]


def principal_axis_xy(points):
    """x, y 의 첫 주축 (길이 1, 부호 무관)."""

    xy = points[:, :2] - points[:, :2].mean(axis=0)
    return np.linalg.svd(xy, full_matrices=False)[2][0]


def end_widths(cup, axis, end=0.3):
    """주축 + 방향 끝 30%, - 방향 끝 30% 구간의 부축 방향 폭 (5~95 퍼센타일 범위, mm)."""

    xy = cup[:, :2] - cup[:, :2].mean(axis=0)
    along = xy @ axis
    across = xy @ np.array([-axis[1], axis[0]])
    lo, hi = np.percentile(along, [2, 98])
    span = hi - lo

    def width(select):
        values = across[select]
        return float(np.subtract(*np.percentile(values, [95, 5]))) if len(values) else 0.0

    return width(along > hi - end * span), width(along < lo + end * span)


def inner_profile(depth_mm, mask, K, T_base_cam, inner=INNER_RATIO):
    """컵 중심부(맨 윗면 중심에서 등가 반지름의 inner 배 이내) 픽셀의 (유효 깊이 비율, base z 중앙값 또는 None).

    중심은 마스크 무게중심이 아니라 맨 윗면(깊이가 가장 가까운 픽셀들)의 무게중심이다.
    비스듬히 보이면 옆면이 마스크에 넓게 들어가 무게중심이 옆면으로 밀리기 때문이다 (위에서 내려다본다는 가정).
    """

    radius = np.sqrt(mask.sum() / np.pi) * inner
    valid = mask & (depth_mm > 0)
    if valid.any():
        nearest = np.percentile(depth_mm[valid], 5)
        v, u = np.nonzero(valid & (depth_mm <= nearest + 15))
    else:
        v, u = np.nonzero(mask)
    cu, cv = u.mean(), v.mean()

    rows, cols = np.indices(mask.shape)
    center = mask & ((cols - cu) ** 2 + (rows - cv) ** 2 <= radius ** 2)
    total = int(center.sum())
    points = _pixels_to_base(depth_mm, center, K, T_base_cam)

    ratio = len(points) / total if total else 0.0
    return ratio, (float(np.median(points[:, 2])) if len(points) else None)


def rim_axis(cup):
    """누운 컵의 x,y 축(입구 = 넓은 쪽을 향함)과 양 끝 폭 차이(mm)."""

    axis = principal_axis_xy(cup)
    w_plus, w_minus = end_widths(cup, axis)
    return (axis if w_plus > w_minus else -axis), abs(w_plus - w_minus)


def classify_state(cup, top_z, inner, table_z=0.0, taper_mm=LYING_TAPER_MM, hollow_mm=HOLLOW_MM):
    """컵 점구름 → (state, 누운 컵이면 입구 쪽을 향한 x,y 축 아니면 None, 판정 값 dict).

    누움: 위에서 본 모양이 사다리꼴(종이컵은 입구가 바닥보다 넓다). 선 컵은 원이라 양 끝 폭이 같다.
    바로 섬 / 뒤집힘: 가운데가 패였거나(입구 안쪽) 깊이가 안 잡히면 바로 섬, 평평하면(막힌 바닥) 뒤집힘.
    """

    axis, taper = rim_axis(cup)
    features = {"taper": taper, "height": top_z - table_z}

    # 화면 가장자리의 선 컵·더미는 비스듬히 보여 사다리꼴처럼 잡히므로 높이로 한 번 더 거른다
    if taper >= taper_mm and features["height"] < MAX_LYING_HEIGHT_MM:
        return "lying", axis, features

    return standing_state(top_z, inner, features, hollow_mm), None, features


def standing_state(top_z, inner, features, hollow_mm=HOLLOW_MM):
    """선 컵의 바로 섬/뒤집힘: 가운데가 패였거나(입구 안쪽) 깊이가 안 잡히면 upright, 평평하면 inverted.

    features 에 판정 값(valid, hollow)을 채운다.
    """

    valid, inner_z = inner
    features["valid"] = valid
    features["hollow"] = None if inner_z is None else top_z - inner_z

    if valid < MIN_INNER_VALID or features["hollow"] > hollow_mm:
        return "upright"

    return "inverted"
