import yaml

from cafe_vision.detector import CLASS_NAMES


def test_dataset_config_matches_model_classes():
    cfg = yaml.safe_load(open("cobot1_ws/src/cafe_vision/training/cup.yaml"))
    assert cfg["names"] == dict(enumerate(CLASS_NAMES))
    assert "kpt_shape" not in cfg
