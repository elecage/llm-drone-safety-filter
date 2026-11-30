"""속도 → 위치 유지 전이 기준점 단위 시험."""

from g1_offboard.hold_anchor import climb_anchor, velocity_to_hold_anchor


def test_transition_captures_altitude():
    # 이륙 고도 1.5 m(NED z −1.5)에서 출발해 2.0 m 에서 정지 명령 — 고도도 현재 값으로 잡아야 한다.
    hold = (0.0, 0.0, -1.5)
    assert velocity_to_hold_anchor(True, (1.0, 2.0, -2.0), hold) == (1.0, 2.0, -2.0)


def test_already_holding_keeps_anchor():
    hold = (1.0, 2.0, -2.0)
    assert velocity_to_hold_anchor(False, (1.1, 2.1, -1.9), hold) == hold


def test_no_position_keeps_anchor():
    hold = (0.0, 0.0, -1.5)
    assert velocity_to_hold_anchor(True, None, hold) == hold


def test_climb_resets_altitude_to_takeoff():
    # 직전 시행이 2.0 m 에서 위치 유지로 끝났어도 새 이륙은 설정 이륙 고도(1.5 m)로 간다.
    assert climb_anchor((0.3, -0.2), 1.5) == (0.3, -0.2, -1.5)


def test_hold_then_climb_sequence():
    hold = velocity_to_hold_anchor(True, (1.0, 2.0, -2.0), (0.0, 0.0, -1.5))
    assert hold[2] == -2.0
    assert climb_anchor((hold[0], hold[1]), 1.5)[2] == -1.5
