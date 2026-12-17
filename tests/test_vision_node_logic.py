import cv2
import numpy as np
import pytest
import yaml

from cafe_vision.detection import build_response, load_mock, mock_response, not_found, pick_candidate
from test_point_cloud import K, LOOK_DOWN, table


def cand(color, mask, conf=0.9, pose=None):
    c = {"color": color, "conf": conf, "mask": mask}
    if pose:
        c["pose"] = pose
    return c


def circle_mask(center, radius):
    m = np.zeros((480, 640), np.uint8)
    cv2.circle(m, center, radius, 1, -1)
    return m.astype(bool)


def rotated_trapezoid(center, deg, half_len=28, half_narrow=17, half_wide=26):
    """영상에서 deg(y 아래 기준) 방향으로 넓은 쪽이 향하는 사다리꼴."""
    t = np.radians(deg)
    ax, ay = np.cos(t), np.sin(t)
    px, py = -ay, ax
    cx, cy = center
    corners = [(-half_len, -half_narrow), (half_len, -half_wide), (half_len, half_wide), (-half_len, half_narrow)]
    return np.array([[cx + a * ax + b * px, cy + a * ay + b * py] for a, b in corners]).round().astype(np.int32)


def poly_mask(poly):
    m = np.zeros((480, 640), np.uint8)
    cv2.fillPoly(m, [poly], 1)
    return m.astype(bool)


def test_build_response_inverted_stack():
    d = table()
    cv2.circle(d, (320, 240), 40, 880, -1)  # 120 mm 더미, 윗면 평평
    r, cloud = build_response(cand("blue", circle_mask((320, 240), 40)), d, K, LOOK_DOWN)
    assert r["found"] and r["state"] == "inverted" and r["color"] == "blue"
    assert np.allclose(r["position"], [0, 0, 120], atol=3)
    assert r["confidence"] == 0.9
    assert len(cloud) >= 50 and (cloud[:, 2] > 5).all()


def test_build_response_upright_open_cup():
    d = table()
    cv2.circle(d, (320, 240), 40, 900, -1)
    cv2.circle(d, (320, 240), 30, 990, -1)
    r, _ = build_response(cand("red", circle_mask((320, 240), 40)), d, K, LOOK_DOWN)
    assert r["state"] == "upright"
    assert r["position"][2] == pytest.approx(100, abs=3)


def test_build_response_lying_rim_direction_from_shape():
    # 영상 -30°(y 아래) = base +30° (LOOK_DOWN 이 y 를 뒤집음)
    d = table()
    poly = rotated_trapezoid((320, 240), -30)
    cv2.fillPoly(d, [poly], 940)
    r, _ = build_response(cand("yellow", poly_mask(poly)), d, K, LOOK_DOWN)
    assert r["found"] and r["state"] == "lying"
    assert r["yaw"] == pytest.approx(30, abs=4) and r["rim_direction"] == pytest.approx(30, abs=4)

    d = table()
    poly = rotated_trapezoid((320, 240), 150)  # 넓은 쪽이 반대
    cv2.fillPoly(d, [poly], 940)
    r, _ = build_response(cand("yellow", poly_mask(poly)), d, K, LOOK_DOWN)
    assert r["yaw"] == pytest.approx(30, abs=4) and r["rim_direction"] == pytest.approx(-150, abs=4)


def test_build_response_message_has_features():
    d = table()
    cv2.circle(d, (320, 240), 40, 880, -1)
    r, _ = build_response(cand("blue", circle_mask((320, 240), 40)), d, K, LOOK_DOWN)
    assert r["message"].startswith("blue inverted (0.90)") and "taper" in r["message"] and "hollow" in r["message"]


def test_build_response_too_few_cup_points():
    r, cloud = build_response(cand("blue", circle_mask((320, 240), 20)), table(), K, LOOK_DOWN)
    assert not r["found"] and "점구름" in r["message"] and len(cloud) == 0


def test_build_response_not_found_without_candidate():
    r, cloud = build_response(None, table(), K, LOOK_DOWN)
    assert not r["found"] and "찾지" in r["message"] and len(cloud) == 0


def test_pick_candidate_filters_color_and_threshold():
    cands = [{"color": "red", "conf": 0.9}, {"color": "blue", "conf": 0.6}, {"color": "blue", "conf": 0.8}]
    assert pick_candidate(cands, "blue", 0.5)["conf"] == 0.8
    assert pick_candidate(cands, "yellow", 0.5) is None
    assert pick_candidate(cands, "", 0.5)["conf"] == 0.9
    assert pick_candidate(cands, "blue", 0.85) is None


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


def test_pick_candidate_skips_masks_cut_by_image_edge():
    edge = np.zeros((48, 64), bool); edge[0:10, 5:15] = True
    inside = np.zeros((48, 64), bool); inside[20:30, 20:30] = True
    cands = [{"color": "blue", "conf": 0.9, "mask": edge}, {"color": "blue", "conf": 0.6, "mask": inside}]
    assert pick_candidate(cands, "blue", 0.5)["conf"] == 0.6


def test_build_response_small_far_cup_has_too_few_points():
    d = table()
    cv2.circle(d, (320, 240), 10, 880, -1)
    r, _ = build_response(cand("blue", circle_mask((320, 240), 10)), d, K, LOOK_DOWN)
    assert not r["found"] and "점구름" in r["message"]


def test_cloud_decides_upright_vs_inverted_over_model():
    """실물에서 모델이 위에서 본 바로 선 컵을 inverted 로 틀림 → 바로 섬/뒤집힘은 점구름(가운데 패임)이 정한다."""
    d = table()
    cv2.circle(d, (320, 240), 40, 900, -1)
    cv2.circle(d, (320, 240), 30, 990, -1)  # 입구 안쪽이 패임 = 바로 섬
    r, _ = build_response(cand("blue", circle_mask((320, 240), 40), pose="inverted"), d, K, LOOK_DOWN)
    assert r["found"] and r["state"] == "upright"
    assert "model inverted" in r["message"]

    d = table()
    cv2.circle(d, (320, 240), 40, 880, -1)  # 윗면 평평 = 뒤집힘
    r, _ = build_response(cand("red", circle_mask((320, 240), 40), pose="upright"), d, K, LOOK_DOWN)
    assert r["state"] == "inverted"


def test_model_standing_is_not_turned_into_lying_by_cloud():
    """누움 여부는 모델이 정한다: 모델이 선 컵이라 하면 점구름이 사다리꼴로 봐도 눕히지 않는다."""
    d = table()
    poly = rotated_trapezoid((320, 240), -30)
    cv2.fillPoly(d, [poly], 940)
    r, _ = build_response(cand("green", poly_mask(poly), pose="inverted"), d, K, LOOK_DOWN)
    assert r["state"] in ("upright", "inverted")


def test_model_lying_takes_rim_direction_from_shape():
    d = table()
    poly = rotated_trapezoid((320, 240), -30)
    cv2.fillPoly(d, [poly], 940)
    r, _ = build_response(cand("green", poly_mask(poly), pose="lying"), d, K, LOOK_DOWN)
    assert r["state"] == "lying" and r["rim_direction"] == pytest.approx(30, abs=4)


def test_model_lying_without_clear_wide_end_is_not_found():
    """입구 쪽을 모르면 거꾸로 세울 수 있으므로 집지 않는다."""
    d = table()
    poly = rotated_trapezoid((320, 240), -30, half_narrow=22, half_wide=22)
    cv2.fillPoly(d, [poly], 940)
    r, _ = build_response(cand("green", poly_mask(poly), pose="lying"), d, K, LOOK_DOWN)
    assert not r["found"] and "입구" in r["message"]
