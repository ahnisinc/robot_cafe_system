import pytest

from coffee_process.grip_check import check_grip, rg2_width_mm, wait_settled

OPEN, CLOSED = -0.558505, 0.785398


class FakeClock:

    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, dt):
        self.t += dt


def test_width_open_and_closed():
    assert rg2_width_mm(OPEN) == pytest.approx(112.7, abs=1)
    assert rg2_width_mm(CLOSED) < 10


def test_wait_settled_returns_after_motion_stops():
    clock = FakeClock()
    read = lambda: OPEN + min(clock.t, 0.3) / 0.3 * (0.5 - OPEN)
    value = wait_settled(read, clock=clock, sleep=clock.sleep)
    assert value == pytest.approx(0.5)
    assert clock.t >= 0.5


def test_wait_settled_waits_min_time_even_if_still():
    clock = FakeClock()
    wait_settled(lambda: 0.1, clock=clock, sleep=clock.sleep)
    assert clock.t >= 0.5


def test_wait_settled_times_out_without_topic():
    clock = FakeClock()
    with pytest.raises(RuntimeError, match="gripper_joint_states"):
        wait_settled(lambda: None, clock=clock, sleep=clock.sleep)


def test_check_grip_rejects_empty_gripper():
    with pytest.raises(RuntimeError, match="컵을 잡지 못했습니다"):
        check_grip(rg2_width_mm(CLOSED), 15.0)


def test_check_grip_accepts_cup_width():
    joint_mid = 0.0
    width = rg2_width_mm(joint_mid)
    assert check_grip(width, 15.0) == width
    assert 15 < width < 112


def test_wait_settled_tolerates_register_flicker():
    """실제 RG2 폭은 0.1 mm 단위라 멈춰 있어도 한두 칸 떨린다 (폭 mm 로 비교)."""
    clock = FakeClock()
    flicker = lambda: 84.0 + 0.2 * (int(clock.t / 0.02) % 2)
    assert wait_settled(flicker, clock=clock, sleep=clock.sleep) == pytest.approx(84.1, abs=0.2)


def test_check_grip_rejects_gripper_that_never_closed():
    with pytest.raises(RuntimeError, match="닫히지 않았습니다"):
        check_grip(rg2_width_mm(OPEN), 15.0)
