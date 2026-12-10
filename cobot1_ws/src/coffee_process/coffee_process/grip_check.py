"""그리퍼 동작 완료 대기와 빈 그리퍼 판정 (ROS 없이 테스트 가능). 폭 단위 mm.

/gripper_joint_states 의 rg2_finger_joint 각도(rad)만 쓴다. 실제·가상 모두 이 토픽을 낸다.
"""

import math
import time

_L1, _L3, _THETA1, _THETA3, _DY = 0.108505, 0.055, 1.41371, 0.76794, -0.0144


def rg2_width_mm(finger_joint):
    """rg2_finger_joint 각도 → 손가락 사이 폭(mm). 열림 ≈ 113, 완전히 닫힘 ≈ 0~7.

    드라이버가 폭(ggwd)을 토픽으로 내지 않아 onrobot_rg_control 의 RG2 링크 상수로 역산한다.
    드라이버가 폭을 직접 내게 되면 그 값으로 바꾼다.
    """

    return 2000.0 * (math.cos(finger_joint + _THETA3) * _L3 + _DY + _L1 * math.cos(_THETA1))


def wait_settled(read, min_wait=0.5, still=0.2, tol=0.5, timeout=10.0, tick=0.02,
                 clock=time.monotonic, sleep=time.sleep):
    """read() 값(폭 mm)이 still 초 동안 tol 안에서 멈출 때까지 기다려 그 값을 돌려준다.

    실제 RG2 폭은 0.1 mm 단위로 한두 칸 떨리므로 tol 은 그보다 넉넉하게 둔다.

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


MAX_CLOSED_WIDTH_MM = 100.0


def check_grip(width, min_width_mm):
    """닫은 뒤 폭(mm)이 너무 좁으면(컵 놓침) 또는 너무 넓으면(안 닫힘) 예외. 폭을 돌려준다."""

    if width > MAX_CLOSED_WIDTH_MM:
        raise RuntimeError(f"그리퍼가 닫히지 않았습니다 (폭 {width:.1f} mm, 안전 스위치·통신 확인)")

    if width < min_width_mm:
        raise RuntimeError(f"컵을 잡지 못했습니다 (그리퍼 폭 {width:.1f} mm < {min_width_mm} mm)")

    return width
