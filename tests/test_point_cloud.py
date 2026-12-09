import numpy as np
import pytest

from cafe_vision.point_cloud import box_points, cup_points, principal_axis_xy, table_height

K = (600.0, 600.0, 320.0, 240.0)
LOOK_DOWN = np.array([[1, 0, 0, 0], [0, -1, 0, 0], [0, 0, -1, 1000.0], [0, 0, 0, 1]])


def table():
    return np.full((480, 640), 1000, np.uint16)


def test_box_points_in_base_frame():
    pts = box_points(table(), (310, 230, 331, 251), K, LOOK_DOWN, step=1)
    assert np.allclose(pts[:, 2], 0)
    assert np.allclose(pts.mean(axis=0)[:2], 0, atol=1)


def test_box_points_skips_zero_depth():
    d = table()
    d[230:251, 310:331] = 0
    d[240, 320] = 1000
    assert len(box_points(d, (310, 230, 331, 251), K, LOOK_DOWN, step=1)) == 1


def test_table_height_from_ring_when_cup_fills_box():
    d = table()
    d[200:280, 280:360] = 880
    assert table_height(d, (280, 200, 360, 280), K, LOOK_DOWN) == pytest.approx(0, abs=1)


def test_table_height_ignores_minor_obstacle_in_ring():
    d = table()
    d[200:280, 280:360] = 880
    d[185:200, 280:330] = 900
    assert table_height(d, (280, 200, 360, 280), K, LOOK_DOWN) == pytest.approx(0, abs=1)


def test_table_height_box_at_image_edge():
    d = table()
    d[200:280, 0:60] = 880
    assert table_height(d, (0, 200, 60, 280), K, LOOK_DOWN) == pytest.approx(0, abs=1)


def test_table_height_none_without_ring():
    assert table_height(table(), (0, 0, 640, 480), K, LOOK_DOWN) is None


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
