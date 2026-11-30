"""속도 → 위치 유지 전이 때의 유지 기준점 (ROS 무관 순수 함수).

offboard 노드는 안전 명령 크기가 ``_VEL_ZERO_THRESH`` 미만이면 PX4 위치 유지로 바꾼다. 전이 첫 tick 에
유지 기준점을 *현재 위치 전체(x, y, z)* 로 잡아야 한다. 종전 구현은 x·y 만 갱신하고 z 를 이륙 고도
(또는 마지막 자세 입력)에 남겨, 이륙 고도보다 높은 곳에서 정지 명령을 받으면 기체를 이륙 고도로
끌어내렸다(사용자 머리 위 경계에서 명령보다 빠른 하강 — 2026-11-16 발견).
"""

from __future__ import annotations

from typing import Optional, Tuple

Ned = Tuple[float, float, float]


def climb_anchor(local_xy_ned: Tuple[float, float], takeoff_altitude_m: float) -> Ned:
    """이륙(CLIMB) 기준점 (NED) — 현재 수평 위치와 설정 이륙 고도.

    위치 유지 전이가 고도를 현재 값으로 잡으므로, 새 이륙마다 고도를 이륙 고도로 되돌려야 한다.
    영속 offboard 노드는 SITL 재시작(시행 경계) 뒤 ARMING → CLIMB 을 다시 밟는데, 되돌리지 않으면
    직전 시행의 유지 고도로 올라가 다음 시행의 출발 위치가 바뀐다.
    """
    return (float(local_xy_ned[0]), float(local_xy_ned[1]), -float(takeoff_altitude_m))


def velocity_to_hold_anchor(active_in_velocity: bool, local_ned: Optional[Ned], hold_ned: Ned) -> Ned:
    """위치 유지 기준점 (NED).

    Args:
        active_in_velocity: 직전 tick 이 속도 모드였는가(속도 → 위치 전이 첫 tick 이면 True).
        local_ned: 현재 위치 추정 (x, y, z) NED. 없으면 None.
        hold_ned: 현재 유지 기준점 (x, y, z) NED.

    Returns:
        전이 첫 tick 이고 위치가 있으면 현재 위치 전체, 아니면 기존 기준점 그대로.
    """
    if active_in_velocity and local_ned is not None:
        return (float(local_ned[0]), float(local_ned[1]), float(local_ned[2]))
    return hold_ned
