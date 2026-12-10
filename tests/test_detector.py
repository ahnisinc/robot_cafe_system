import numpy as np
import pytest

from cafe_vision.detector import CLASS_NAMES, COLORS, YoloCupDetector, check_model, classify_color_hsv


class Array:

    def __init__(self, values):
        self.values = np.array(values)

    def cpu(self):
        return self

    def numpy(self):
        return self.values


class Result:
    """ultralytics seg Results 대역: retina_masks=True 라 masks.data 가 원본 크기."""

    def __init__(self, classes, confs, masks):
        self.boxes = type("Boxes", (), {"cls": Array(classes), "conf": Array(confs)})()
        self.masks = None if masks is None else type("Masks", (), {"data": Array(masks)})()


def detector(result, seen=None):
    d = YoloCupDetector.__new__(YoloCupDetector)

    def model(image, **kwargs):
        if seen is not None:
            seen.update(kwargs)
        return [result]

    d.model = model
    return d


def square_mask(shape=(100, 120)):
    m = np.zeros(shape, np.uint8)
    m[10:50, 10:50] = 1
    return m


def test_class_names_are_color_times_pose():
    assert COLORS == ("red", "green", "blue")
    assert CLASS_NAMES[:3] == ("red_upright", "red_fallen", "red_inverted")
    assert len(CLASS_NAMES) == 9 and CLASS_NAMES[-1] == "blue_inverted"


def test_seg_result_becomes_color_pose_and_mask():
    cands = detector(Result([7.0], [0.87], [square_mask()])).detect(np.zeros((100, 120, 3), np.uint8))
    assert len(cands) == 1
    c = cands[0]
    assert c["color"] == "blue" and c["pose"] == "lying"
    assert c["conf"] == pytest.approx(0.87)
    assert c["mask"].shape == (100, 120) and c["mask"].dtype == bool
    assert c["mask"][30, 30] and not c["mask"][80, 80]


def test_inference_settings_match_model_spec():
    seen = {}
    detector(Result([], [], None), seen).detect(np.zeros((10, 10, 3), np.uint8))
    assert seen["agnostic_nms"] is True and seen["retina_masks"] is True
    assert seen["imgsz"] == 640 and seen["conf"] == 0.25 and seen["iou"] == 0.70


def test_no_masks_means_no_candidates():
    assert detector(Result([], [], None)).detect(np.zeros((100, 120, 3), np.uint8)) == []


def test_mask_size_mismatch_is_an_error():
    with pytest.raises(RuntimeError, match="해상도"):
        detector(Result([0.0], [0.9], [square_mask((50, 60))])).detect(np.zeros((100, 120, 3), np.uint8))


def test_model_must_be_seg_with_nine_classes():
    good = type("M", (), {"task": "segment", "names": dict(enumerate(CLASS_NAMES))})()
    check_model(good)
    bad_names = {0: "yellow", 1: "blue", 2: "red"}
    for bad in ({"task": "detect", "names": good.names}, {"task": "segment", "names": bad_names}):
        with pytest.raises(RuntimeError):
            check_model(type("M", (), bad)())


@pytest.mark.parametrize(
    "bgr, expected",
    [
        ((9, 2, 116), "red"),
        ((10, 20, 180), "red"),
        ((68, 129, 65), "green"),
        ((122, 138, 64), "green"),
        ((166, 69, 0), "blue"),
    ],
)
def test_classify_color_hsv_distinguishes_real_cups(bgr, expected):
    img = np.zeros((100, 120, 3), np.uint8)
    mask = square_mask().astype(bool)
    img[mask] = bgr
    assert classify_color_hsv(img, mask) == expected


def test_hsv_overrides_misclassified_mint_green_cup():
    img = np.zeros((100, 120, 3), np.uint8)
    mask = square_mask()
    img[mask.astype(bool)] = (122, 138, 64)
    cands = detector(Result([6.0], [0.96], [mask])).detect(img)
    assert cands[0]["color"] == "green" and cands[0]["pose"] == "upright"
