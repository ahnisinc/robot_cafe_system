import yaml

from cafe_vision.detector import COLORS


def test_dataset_config_matches_colors():
    cfg = yaml.safe_load(open("cobot1_ws/src/cafe_vision/training/cup.yaml"))
    assert cfg["names"] == dict(enumerate(COLORS))
    assert "kpt_shape" not in cfg
