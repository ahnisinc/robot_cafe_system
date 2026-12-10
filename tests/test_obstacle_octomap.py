import numpy as np
import pytest

from cafe_vision.obstacle import (
    build_obstacle_and_excluded_clouds,
    combine_exclusion_mask,
    normalize_compressed_topic,
)


@pytest.mark.parametrize(
    "topic, kind, expected",
    [
        ("/camera/color/image_raw", "color", "/camera/color/image_raw/compressed"),
        ("/camera/color/image_raw/", "color", "/camera/color/image_raw/compressed"),
        ("/camera/color/image_raw/compressed", "color", "/camera/color/image_raw/compressed"),
        ("/camera/aligned_depth_to_color/image_raw", "depth", "/camera/aligned_depth_to_color/image_raw/compressedDepth"),
        ("/camera/aligned_depth_to_color/image_raw/compressed", "depth", "/camera/aligned_depth_to_color/image_raw/compressedDepth"),
        ("/camera/aligned_depth_to_color/image_raw/compressedDepth", "depth", "/camera/aligned_depth_to_color/image_raw/compressedDepth"),
    ],
)
def test_normalize_compressed_topic(topic, kind, expected):
    assert normalize_compressed_topic(topic, kind) == expected


def test_combine_exclusion_mask_unions_and_dilates():
    m1 = np.zeros((60, 80), dtype=bool)
    m1[20:30, 20:30] = True
    m2 = np.zeros((60, 80), dtype=bool)
    m2[40:45, 50:55] = True

    combined = combine_exclusion_mask((60, 80), [{"mask": m1}, {"mask": m2}], dilate_px=3)
    assert combined[25, 25] and combined[42, 52]
    assert combined[18, 25]  # dilated margin around m1
    assert not combined[5, 5]


def test_obstacle_cloud_excludes_yolo_seg_cups():
    K = (500.0, 500.0, 40.0, 30.0)
    T_base_cam = np.array([
        [1.0, 0.0, 0.0, 400.0],
        [0.0, -1.0, 0.0, 0.0],
        [0.0, 0.0, -1.0, 500.0],
        [0.0, 0.0, 0.0, 1.0],
    ])
    depth = np.full((60, 80), 400, dtype=np.uint16)
    cup_mask = np.zeros((60, 80), dtype=bool)
    cup_mask[20:40, 10:25] = True
    depth[cup_mask] = 320

    obs_mask = np.zeros((60, 80), dtype=bool)
    obs_mask[20:40, 55:70] = True
    depth[obs_mask] = 300

    obstacle_pts, excluded_pts = build_obstacle_and_excluded_clouds(
        depth,
        [{"color": "blue", "pose": "upright", "conf": 0.95, "mask": cup_mask}],
        K,
        T_base_cam,
        step=2,
        dilate_px=2,
    )

    assert len(excluded_pts) > 0
    assert len(obstacle_pts) > 0
    assert np.all(excluded_pts[:, 0] < 395.0)
    cup_side_high = obstacle_pts[(obstacle_pts[:, 0] < 395.0) & (obstacle_pts[:, 2] > 140.0)]
    assert len(cup_side_high) == 0
    obs_side_high = obstacle_pts[(obstacle_pts[:, 0] > 405.0) & (obstacle_pts[:, 2] > 180.0)]
    assert len(obs_side_high) > 0
