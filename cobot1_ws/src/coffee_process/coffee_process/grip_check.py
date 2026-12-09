"""그리퍼 동작 완료 대기와 빈 그리퍼 판정 (ROS 없이 테스트 가능).

/gripper_joint_states 의 rg2_finger_joint 각도(rad)만 쓴다. 실제·가상 모두 이 토픽을 낸다.
"""

import math
import time

_L1, _L3, _THETA1, _THETA3, _DY = 0.108505, 0.055, 1.41371, 0.76794, -0.0144


def rg2_width_mm(finger_joint):
    """rg2_finger_joint 각도 → 손가락 사이 폭(mm). 열림 ≈ 113, 완전히 닫힘 ≈ 0~7."""

    return 2000.0 * (math.cos(finger_joint + _THETA3) * _L3 + _DY + _L1 * math.cos(_THETA1))


def wait_settled(read, min_wait=0.5, still=0.2, tol=0.002, timeout=5.0, tick=0.02,
                 clock=time.monotonic, sleep=time.sleep):
    """손가락 각도가 still 초 동안 tol 안에서 멈출 때까지 기다려 그 값을 돌려준다.

    명령 직후엔 아직 안 움직였을 수 있어 min_wait 동안은 멈춤으로 보지 않는다.
    """

    start = since = clock()
    last = None

    while True:
        now = clock()
        value = read()

        if value is None or last is None or abs(value - last) > tol:
            last, since = value, now
        elif now - start >= min_wait and now - since >= still:
            return value

        if now - start > timeout:
            raise RuntimeError("그리퍼가 멈추지 않거나 /gripper_joint_states 가 들어오지 않습니다")

        sleep(tick)


def check_grip(finger_joint, min_width_mm):
    """닫은 뒤 폭이 min_width_mm 보다 좁으면 컵을 놓친 것으로 보고 예외. 폭(mm)을 돌려준다."""

    width = rg2_width_mm(finger_joint)

    if width < min_width_mm:
        raise RuntimeError(f"컵을 잡지 못했습니다 (그리퍼 폭 {width:.1f} mm < {min_width_mm} mm)")

    return width
