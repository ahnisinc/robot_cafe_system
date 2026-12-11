import pytest

from robot_driver.robot_driver import RobotDriver

MANUAL, AUTONOMOUS = 0, 1


class FakeAdapter:
    """DoosanAdapter 의 TCP·로봇 모드 함수만 흉내낸다. TCP 등록·변경은 수동 모드에서만 된다 (실제 컨트롤러와 같음)."""

    def __init__(self, current="", registered=(), fail_add=False):
        self.current = current
        self.registered = set(registered) | ({current} if current else set())
        self.mode = AUTONOMOUS
        self.fail_add = fail_add
        self.calls = []

    def set_robot_mode(self, manual):
        mode = MANUAL if manual else AUTONOMOUS
        self.calls.append(("mode", mode))
        self.mode = mode
        return True

    def add_tcp(self, name, pos):
        self.calls.append(("add_tcp", name, list(pos)))
        if self.mode != MANUAL or self.fail_add:
            return False
        self.registered.add(name)
        return True

    def set_tcp(self, name):
        self.calls.append(("set_tcp", name))
        if self.mode != MANUAL or name not in self.registered:
            return False
        self.current = name
        return True

    def get_tcp(self):
        return self.current


def driver(adapter):
    d = RobotDriver.__new__(RobotDriver)
    d.adapter = adapter
    return d


OFFSET = [0.45, 2.63, 227.7, 0.0, 0.0, 0.0]


def test_virtual_registers_tcp_in_manual_mode_then_returns_to_autonomous():
    dsr = FakeAdapter()
    assert driver(dsr).apply_tcp({"name": "GripperDA_v1", "offset": OFFSET}) == "GripperDA_v1"
    assert dsr.calls == [
        ("mode", MANUAL),
        ("add_tcp", "GripperDA_v1", OFFSET),
        ("set_tcp", "GripperDA_v1"),
        ("mode", AUTONOMOUS),
    ]


def test_active_tcp_is_left_alone():
    dsr = FakeAdapter(current="GripperDA_v1")
    assert driver(dsr).apply_tcp({"name": "GripperDA_v1", "offset": OFFSET}) == "GripperDA_v1"
    assert dsr.calls == []


def test_real_only_checks_tcp_set_on_pendant():
    """실제(offset 없음)는 로봇 모드를 바꾸거나 TCP 를 등록하지 않고, 켜진 TCP 가 맞는지만 본다."""
    dsr = FakeAdapter(current="GripperDA_v1")
    assert driver(dsr).apply_tcp({"name": "GripperDA_v1"}) == "GripperDA_v1"
    assert dsr.calls == []


def test_real_wrong_tcp_stops_driver_without_touching_controller():
    """TCP 가 다르면 목표가 플랜지 기준이 되어 약 23 cm 어긋나므로 시작하지 않는다."""
    dsr = FakeAdapter(current="", registered=["GripperDA_v1"])
    with pytest.raises(RuntimeError, match="GripperDA_v1"):
        driver(dsr).apply_tcp({"name": "GripperDA_v1"})
    assert dsr.calls == []


def test_failed_register_still_returns_to_autonomous():
    dsr = FakeAdapter(fail_add=True)
    with pytest.raises(RuntimeError, match="GripperDA_v1"):
        driver(dsr).apply_tcp({"name": "GripperDA_v1", "offset": OFFSET})
    assert dsr.calls[-1] == ("mode", AUTONOMOUS) and dsr.mode == AUTONOMOUS
