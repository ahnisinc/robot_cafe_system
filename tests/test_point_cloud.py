import cv2
import numpy as np
import pytest

from cafe_vision.point_cloud import (
    classify_state,
    cup_points,
    end_widths,
    inner_profile,
    mask_points,
    principal_axis_xy,
    table_height,
)

K = (600.0, 600.0, 320.0, 240.0)
LOOK_DOWN = np.array([[1, 0, 0, 0], [0, -1, 0, 0], [0, 0, -1, 1000.0], [0, 0, 0, 1]])


def table():
    return np.full((480, 640), 1000, np.uint16)


def circle_mask(center, radius):
    m = np.zeros((480, 640), np.uint8)
    cv2.circle(m, center, radius, 1, -1)
    return m.astype(bool)


def trapezoid(x0, x1, half0, half1, cy=240):
    """영상 가로 방향 사다리꼴: x0 쪽 반높이 half0, x1 쪽 반높이 half1 (픽셀)."""
    return np.array([[x0, cy - half0], [x1, cy - half1], [x1, cy + half1], [x0, cy + half0]], np.int32)


def poly_mask(poly):
    m = np.zeros((480, 640), np.uint8)
    cv2.fillPoly(m, [poly], 1)
    return m.astype(bool)


def state_of(d, mask):
    pts = mask_points(d, mask, K, LOOK_DOWN, step=1)
    cup = cup_points(pts, table_height(d, mask, K, LOOK_DOWN))
    top = np.percentile(cup[:, 2], 95)
    return classify_state(cup, top, inner_profile(d, mask, K, LOOK_DOWN))


def test_mask_points_and_table_from_mask_ring():
    d = table()
    cv2.circle(d, (320, 240), 40, 880, -1)
    m = circle_mask((320, 240), 40)
    pts = mask_points(d, m, K, LOOK_DOWN, step=1)
    assert np.allclose(pts[:, 2], 120, atol=0.5)
    assert np.allclose(pts.mean(axis=0)[:2], 0, atol=1)
    assert table_height(d, m, K, LOOK_DOWN) == pytest.approx(0, abs=1)


def test_mask_points_skips_zero_depth():
    d = table()
    m = circle_mask((320, 240), 10)
    d[m] = 0
    d[240, 320] = 1000
    assert len(mask_points(d, m, K, LOOK_DOWN, step=1)) == 1


def test_table_height_ignores_minor_obstacle_in_ring():
    d = table()
    cv2.circle(d, (320, 240), 40, 880, -1)
    d[190:205, 300:340] = 900
    assert table_height(d, circle_mask((320, 240), 40), K, LOOK_DOWN) == pytest.approx(0, abs=1)


def test_table_height_mask_at_image_edge():
    d = table()
    cv2.circle(d, (20, 240), 40, 880, -1)
    assert table_height(d, circle_mask((20, 240), 40), K, LOOK_DOWN) == pytest.approx(0, abs=1)


def test_table_height_none_without_ring():
    assert table_height(table(), np.ones((480, 640), bool), K, LOOK_DOWN) is None


def test_cup_points_drops_table():
    pts = np.array([[0, 0, 0.0], [0, 0, 4.0], [0, 0, 6.0], [0, 0, 120.0]])
    assert cup_points(pts, 0.0).tolist() == [[0, 0, 6.0], [0, 0, 120.0]]


def test_principal_axis_of_rotated_rectangle():
    t = np.radians(30)
    s = np.linspace(-60, 60, 200)
    pts = np.column_stack([s * np.cos(t), s * np.sin(t), np.zeros_like(s)])
    pts[:, :2] += np.random.default_rng(0).normal(0, 3, (200, 2))
    axis = principal_axis_xy(pts)
    assert abs(np.dot(axis, [np.cos(t), np.sin(t)])) == pytest.approx(1, abs=0.01)


def test_end_widths_of_trapezoid():
    d = table()
    poly = trapezoid(292, 349, 17, 26)
    cv2.fillPoly(d, [poly], 940)
    m = poly_mask(poly)
    cup = cup_points(mask_points(d, m, K, LOOK_DOWN, step=1), 0.0)
    w_plus, w_minus = end_widths(cup, np.array([1.0, 0.0]))
    assert w_plus - w_minus > 10


def test_lying_trapezoid_is_lying_with_rim_at_wide_end():
    d = table()
    poly = trapezoid(292, 349, 17, 26)
    cv2.fillPoly(d, [poly], 940)
    state, axis, features = state_of(d, poly_mask(poly))
    assert state == "lying"
    assert np.dot(axis, [1, 0]) > 0.9
    assert features["taper"] > 8


def test_lying_trapezoid_reversed_points_other_way():
    d = table()
    poly = trapezoid(292, 349, 26, 17)
    cv2.fillPoly(d, [poly], 940)
    state, axis, _ = state_of(d, poly_mask(poly))
    assert state == "lying" and np.dot(axis, [1, 0]) < -0.9


def test_round_standing_cup_is_not_lying():
    d = table()
    cv2.circle(d, (320, 240), 40, 880, -1)
    state, axis, features = state_of(d, circle_mask((320, 240), 40))
    assert state != "lying" and axis is None
    assert abs(features["taper"]) < 8


def test_standing_inverted_flat_top():
    d = table()
    cv2.circle(d, (320, 240), 40, 880, -1)
    assert state_of(d, circle_mask((320, 240), 40))[0] == "inverted"


def test_standing_upright_hollow():
    d = table()
    cv2.circle(d, (320, 240), 40, 900, -1)
    cv2.circle(d, (320, 240), 30, 990, -1)
    state, _, features = state_of(d, circle_mask((320, 240), 40))
    assert state == "upright" and features["hollow"] > 15


def test_standing_upright_when_inside_has_no_depth():
    d = table()
    cv2.circle(d, (320, 240), 40, 900, -1)
    cv2.circle(d, (320, 240), 30, 0, -1)
    assert state_of(d, circle_mask((320, 240), 40))[0] == "upright"


def test_tall_tapered_stack_is_not_lying():
    """비스듬히 보여 사다리꼴로 잡힌 컵 더미: 누운 컵은 입구 지름(약 80 mm)보다 높을 수 없다."""
    xs = np.linspace(-45, 45, 60)
    pts = [[x, y, 120.0] for x in xs for y in np.linspace(-(27 + 0.15 * (x + 45)), 27 + 0.15 * (x + 45), 20)]
    cup = np.array(pts)
    state, axis, features = classify_state(cup, 120.0, (1.0, 120.0), table_z=0.0)
    assert state == "inverted" and axis is None and features["taper"] >= 8


def test_inner_center_follows_top_not_side_wall():
    """비스듬히 보여 옆면이 넓게 잡힌 뒤집힌 컵: 가운데 판정은 마스크 무게중심이 아니라 맨 윗면 중심에서."""
    d = table()
    cv2.circle(d, (340, 240), 25, 880, -1)
    d[215:265, 260:315] = 990
    mask = circle_mask((340, 240), 25)
    mask[215:265, 260:315] = True
    assert state_of(d, mask)[0] == "inverted"
