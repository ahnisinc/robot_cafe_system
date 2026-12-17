"""압축 토픽 보정 및 YOLO-seg 객체 제외 장애물 점구름 생성 (ROS 없이 테스트 가능한 순수 함수).

깊이 영상에서 YOLO-seg 로 탐지된 객체(컵) 마스크를 팽창(dilate)해 제외한 점구름을 만들어
OctoMap 에 장애물만 반영되고, 파지 대상 컵은 OctoMap 에서 제외되도록 한다.
"""

import cv2
import numpy as np

from .point_cloud import _to_base

NO_CLOUD = np.empty((0, 3), dtype=float)


def normalize_compressed_topic(topic, kind):
    """raw 영상/깊이 토픽 이름이 들어오면 compressed / compressedDepth 토픽으로 보정한다.

    kind: "color" → ".../compressed", "depth" → ".../compressedDepth"
    """

    cleaned = str(topic).strip().rstrip("/")
    if not cleaned:
        return cleaned

    if kind == "color":
        if cleaned.endswith("/compressed"):
            return cleaned
        return cleaned + "/compressed"

    if kind == "depth":
        if cleaned.endswith("/compressedDepth"):
            return cleaned
        if cleaned.endswith("/compressed"):
            return cleaned[: -len("/compressed")] + "/compressedDepth"
        return cleaned + "/compressedDepth"

    raise ValueError(f"Unknown topic kind: {kind!r} (expected 'color' or 'depth')")


def combine_exclusion_mask(shape, candidates, dilate_px=12):
    """YOLO-seg 후보들의 마스크를 모두 합치고 dilate_px 만큼 확장한 bool 마스크.

    컵 테두리의 깊이 노이즈가 OctoMap 장애물로 새어 들어가지 않도록 여유 폭을 둔다.
    """

    combined = np.zeros(shape[:2], dtype=np.uint8)
    has_any = False

    for candidate in candidates or ():
        mask = candidate.get("mask")
        if mask is None:
            continue
        combined |= np.asarray(mask, dtype=bool).astype(np.uint8)
        has_any = True

    if not has_any:
        return np.zeros(shape[:2], dtype=bool)

    if dilate_px > 0:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * dilate_px + 1, 2 * dilate_px + 1))
        combined = cv2.dilate(combined, kernel)

    return combined.astype(bool)


def _project_selected(depth_mm, select, K, T_base_cam, min_z_mm, max_z_mm):
    """선택된 픽셀을 base 좌표(mm)로 역투영하고 z 범위로 거른다."""

    v, u = np.nonzero(select)
    if len(v) == 0:
        return NO_CLOUD

    pts = _to_base(u.astype(float), v.astype(float), depth_mm[v, u].astype(float), K, T_base_cam)
    keep = (pts[:, 2] >= min_z_mm) & (pts[:, 2] <= max_z_mm)
    return pts[keep] if keep.any() else NO_CLOUD


def build_obstacle_and_excluded_clouds(
    depth_mm,
    candidates,
    K,
    T_base_cam,
    step=4,
    dilate_px=12,
    min_range_mm=150.0,
    max_range_mm=1500.0,
    min_z_mm=-50.0,
    max_z_mm=1000.0,
):
    """깊이 영상 + YOLO-seg 후보 → (장애물 점구름 mm, 제외된 객체 점구름 mm).

    - obstacle_cloud: YOLO-seg 마스크(팽창 포함) 바깥의 모든 유효 깊이 점 (OctoMap 입력)
    - excluded_cloud: YOLO-seg 마스크(팽창 포함) 안쪽의 유효 깊이 점 (OctoMap 기존 복셀 삭제용)
    """

    depth = np.asarray(depth_mm)
    excl_mask = combine_exclusion_mask(depth.shape, candidates, dilate_px=dilate_px)

    grid = np.zeros(depth.shape, dtype=bool)
    grid[::step, ::step] = True
    valid = grid & (depth >= min_range_mm) & (depth <= max_range_mm)

    obstacle_pts = _project_selected(depth, valid & ~excl_mask, K, T_base_cam, min_z_mm, max_z_mm)
    excluded_pts = _project_selected(depth, valid & excl_mask, K, T_base_cam, min_z_mm, max_z_mm)

    return obstacle_pts, excluded_pts
