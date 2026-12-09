import numpy as np
import pytest

from cafe_vision.detector import COLORS, YoloCupDetector


class Array:

    def __init__(self, values):
        self.values = np.array(values)

    def cpu(self):
        return self

    def numpy(self):
        return self.values


class Result:

    def __init__(self, classes, confs, polygons):
        self.boxes = type("Boxes", (), {"cls": Array(classes), "conf": Array(confs)})()
        self.masks = None if polygons is None else type("Masks", (), {"xy": polygons})()


def detector(result):
    d = YoloCupDetector.__new__(YoloCupDetector)
    d.model = lambda image, verbose=False: [result]
    return d


def test_seg_result_becomes_color_and_mask():
    square = np.array([[10, 10], [50, 10], [50, 50], [10, 50]], np.float32)
    cands = detector(Result([1.0], [0.87], [square])).detect(np.zeros((100, 120, 3), np.uint8))
    assert len(cands) == 1
    assert cands[0]["color"] == "blue" and cands[0]["conf"] == pytest.approx(0.87)
    mask = cands[0]["mask"]
    assert mask.shape == (100, 120) and mask.dtype == bool
    assert mask[30, 30] and not mask[80, 80]


def test_no_masks_means_no_candidates():
    assert detector(Result([], [], None)).detect(np.zeros((100, 120, 3), np.uint8)) == []


def test_colors_order():
    assert COLORS == ("yellow", "blue", "red")
