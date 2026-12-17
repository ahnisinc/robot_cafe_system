"""cafe_bringup URDF: M0609 + RG2 + 브라켓 + D435i. ROS 환경(source scripts/cafe_env.sh)에서만 돈다."""

import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

XACRO = Path(__file__).resolve().parents[1] / "cobot1_ws/src/cafe_bringup/urdf/cafe_robot.urdf.xacro"


@pytest.fixture(scope="module")
def urdf():
    if not shutil.which("xacro") or "dsr_description2" not in os.environ.get("AMENT_PREFIX_PATH", ""):
        pytest.skip("ROS 환경이 아님 (source scripts/cafe_env.sh)")
    if not XACRO.exists():
        pytest.fail(f"{XACRO} 없음")

    out = subprocess.run(
        ["xacro", str(XACRO), "mode:=virtual", "host:=127.0.0.1", "port:=12345", "model:=m0609"],
        capture_output=True, text=True, check=True,
    ).stdout
    return ET.fromstring(out)


def parents(urdf):
    return {j.find("child").get("link"): j.find("parent").get("link") for j in urdf.findall("joint")}


def test_urdf_has_d435i_on_bracket(urdf):
    links = {link.get("name") for link in urdf.findall("link")}
    assert {"bracket_link", "camera_link", "camera_color_optical_frame", "camera_gyro_optical_frame"} <= links
    up = parents(urdf)
    link = "camera_link"
    while link in up and link != "bracket_link":
        link = up[link]
    assert link == "bracket_link"


def test_urdf_camera_chain_from_link_6(urdf):
    up = parents(urdf)
    chain = ["camera_color_optical_frame"]
    while chain[-1] in up:
        chain.append(up[chain[-1]])
    assert "link_6" in chain and "tool0" in chain


def test_urdf_has_gripper_finger_joint(urdf):
    assert "rg2_finger_joint" in {j.get("name") for j in urdf.findall("joint")}
