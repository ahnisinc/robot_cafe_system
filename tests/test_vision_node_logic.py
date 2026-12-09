import cv2
import numpy as np
import pytest
import yaml

from cafe_vision.detection import build_response, load_mock, mock_response, not_found
from test_point_cloud import K, LOOK_DOWN, table


def cand(state, box, rim=(320, 240), bottom=(320, 240), conf=0.9):
    return {"state": state, "conf": conf, "box": box, "rim_px": rim, "bottom_px": bottom}


def rotated_rect(center, length, width, deg):
    return cv2.boxPoints((center, (length, width), deg)).astype(np.int32)


def end_points(center, half_len, deg):
    t = np.radians(deg)
    dx, dy = half_len * np.cos(t), half_len * np.sin(t)
    return (center[0] + dx, center[1] + dy), (center[0] - dx, center[1] - dy)


def test_build_response_inverted_stack_height():
    d = table()
    cv2.circle(d, (320, 240), 40, 880, -1)
    r, cloud = build_response(cand("inverted", (275, 195, 365, 285)), d, K, LOOK_DOWN)
    assert r["found"] and np.allclose(r["position"], [0, 0, 120], atol=3)
    assert r["confidence"] == 0.9
    assert len(cloud) >= 50 and (cloud[:, 2] > 5).all()


def test_build_response_open_cup_uses_rim_height():
    d = table()
    cv2.circle(d, (320, 240), 40, 900, -1)
    cv2.circle(d, (320, 240), 30, 990, -1)
    r, _ = build_response(cand("upright", (275, 195, 365, 285)), d, K, LOOK_DOWN)
    assert r["position"][2] == pytest.approx(100, abs=3)


def test_build_response_lying_axis_from_cloud():
    d = table()
    cv2.fillPoly(d, [rotated_rect((320, 240), 120, 50, -30)], 940)
    rim, bottom = end_points((320, 240), 50, -30)
    box = (250, 190, 390, 290)

    r, _ = build_response(cand("lying", box, rim, bottom), d, K, LOOK_DOWN)
    assert r["found"]
    assert r["yaw"] == pytest.approx(30, abs=2)
    assert r["rim_direction"] == pytest.approx(30, abs=2)

    r, _ = build_response(cand("lying", box, bottom, rim), d, K, LOOK_DOWN)
    assert r["yaw"] == pytest.approx(30, abs=2)
    assert r["rim_direction"] == pytest.approx(-150, abs=2)


def test_build_response_too_few_cup_points():
    r, cloud = build_response(cand("upright", (300, 220, 340, 260)), table(), K, LOOK_DOWN)
    assert not r["found"] and "점구름" in r["message"] and len(cloud) == 0


def test_build_response_not_found_without_candidate():
    r, cloud = build_response(None, table(), K, LOOK_DOWN)
    assert not r["found"] and "찾지" in r["message"] and len(cloud) == 0


def test_build_response_lying_without_keypoint_is_not_found():
    d = table()
    cv2.fillPoly(d, [rotated_rect((320, 240), 120, 50, -30)], 940)
    r, _ = build_response(cand("lying", (250, 190, 390, 290), (0.0, 0.0), (270, 240)), d, K, LOOK_DOWN)
    assert r["found"] is False
    assert "키포인트" in r["message"]


def test_mock_files_are_inside_virtual_workspace():
    ws = yaml.safe_load(open("config/robot/virtual/poses.yaml"))["workspace"]
    for name in ("upright", "inverted", "lying"):
        mock = load_mock(f"config/robot/virtual/mock/{name}.yaml")
        assert mock["found"] is True and mock["state"] == name
        p = mock["position"]
        assert all(lo <= v <= hi for v, (lo, hi) in zip(p, (ws["x"], ws["y"], ws["z"])))


def test_decode_compressed_depth_png_roundtrip():
    from cafe_vision.detection import decode_compressed_depth

    depth = np.zeros((480, 640), np.uint16)
    depth[100:200, 100:200] = 1234
    png = cv2.imencode(".png", depth)[1].tobytes()
    data = np.zeros(3, np.float32).tobytes() + png
    assert np.array_equal(decode_compressed_depth("16UC1; compressedDepth png", data), depth)

    with pytest.raises(ValueError):
        decode_compressed_depth("16UC1; compressedDepth rvl", data)


def test_mock_without_color_answers_any():
    mock = load_mock("config/robot/virtual/mock/inverted.yaml")
    r = mock_response(mock, "red")
    assert r["found"] and r["color"] == "red" and r["state"] == "inverted"


def test_mock_with_other_color_is_not_found():
    mock = {**load_mock("config/robot/virtual/mock/inverted.yaml"), "color": "blue"}
    assert mock_response(mock, "blue")["found"]
    r = mock_response(mock, "red")
    assert not r["found"] and "red" in r["message"]


def test_not_found_has_color_field():
    assert not_found("x")["color"] == ""
