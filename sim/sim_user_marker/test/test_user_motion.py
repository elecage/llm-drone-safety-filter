"""user_motion — 사용자 교란 궤적·잡음 (ADR-0051 D12)."""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sim_user_marker.user_motion import (  # noqa: E402
    MOTION_DURATION_S,
    NOISE_HALF_WIDTH_M,
    horizontal_direction,
    level_speed,
    measured_position,
    should_start,
    true_position,
)

P0 = (-0.5, 2.0, 0.95)


def test_level_speeds():
    assert level_speed('L1') == 0.0
    assert level_speed('L2') == 0.15
    assert level_speed('L3') == 0.30
    with pytest.raises(ValueError):
        level_speed('L4')


def test_should_start_at_boundary():
    drone = (P0[0] + 1.05, P0[1], P0[2])
    assert should_start(P0, drone, 1.05) is True
    assert should_start(P0, drone, 1.04) is False


def test_direction_is_horizontal_unit():
    d = horizontal_direction(P0, (P0[0] + 0.6, P0[1] - 0.8, P0[2] + 0.7))
    assert d == pytest.approx((0.6, -0.8, 0.0))
    assert horizontal_direction(P0, (P0[0], P0[1], P0[2] + 1.0)) is None


def test_true_position_profile():
    d = (1.0, 0.0, 0.0)
    assert true_position(P0, d, 0.3, None, 5.0) == P0          # 시작 전
    assert true_position(P0, d, 0.3, 1.0, 0.5) == P0           # 시작 시각 이전
    assert true_position(P0, d, 0.3, 1.0, 2.0)[0] == pytest.approx(P0[0] + 0.3)
    end = true_position(P0, d, 0.3, 1.0, 1.0 + MOTION_DURATION_S + 5.0)
    assert end[0] == pytest.approx(P0[0] + 0.3 * MOTION_DURATION_S)  # 3 s 후 정지
    assert true_position(P0, d, 0.0, 1.0, 3.0) == P0           # L1 이동 없음


def test_speed_bound_respected():
    # 이론 가정 (B2): 사용자 속도 크기 <= v_bar.
    d = horizontal_direction(P0, (1.0, 0.5, 1.6))
    for v in (0.15, 0.30):
        a = true_position(P0, d, v, 0.0, 1.0)
        b = true_position(P0, d, v, 0.0, 1.02)
        assert math.dist(a, b) / 0.02 <= v + 1e-9


def test_noise_bounded_and_reproducible():
    r1, r2 = random.Random(7), random.Random(7)
    for _ in range(2000):
        m = measured_position(P0, r1)
        assert max(abs(m[k] - P0[k]) for k in range(3)) <= NOISE_HALF_WIDTH_M
        assert math.dist(m, P0) <= NOISE_HALF_WIDTH_M * math.sqrt(3) + 1e-12  # epsilon (B3)
        assert m == measured_position(P0, r2)
