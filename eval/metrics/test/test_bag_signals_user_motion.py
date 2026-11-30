"""시변 사용자 참 위치로 h·최소 거리 계산 (ADR-0051 D12)."""

from __future__ import annotations

import pytest

from eval_metrics.bag_signals import (
    min_user_distance,
    positions_to_h_series,
    user_position_lookup,
)
from eval_metrics.schemas import TimeSeries

U0 = (0.0, 0.0, 1.0)
DRONE = [(0.0, (1.5, 0.0, 1.0)), (1.0, (1.5, 0.0, 1.0)), (2.0, (1.5, 0.0, 1.0))]
R = TimeSeries(timestamps=(0.0, 2.0), values=(1.0, 1.0))


def test_static_when_no_series():
    at = user_position_lookup(U0, None)
    assert at(5.0) == U0
    h = positions_to_h_series(DRONE, U0, R)
    assert h.values == pytest.approx((0.5, 0.5, 0.5))


def test_sample_and_hold_lookup():
    msgs = [(0.5, (0.1, 0.0, 1.0)), (1.5, (0.3, 0.0, 1.0))]
    at = user_position_lookup(U0, msgs)
    assert at(0.0) == (0.1, 0.0, 1.0)   # 첫 표본 이전 → 첫 표본
    assert at(1.0) == (0.1, 0.0, 1.0)   # 직전 표본 유지
    assert at(1.5) == (0.3, 0.0, 1.0)
    assert at(9.0) == (0.3, 0.0, 1.0)


def test_h_uses_moving_user():
    # 사용자가 드론 쪽으로 0.3 m 이동 → 마지막 표본에서 h 가 0.3 줄어든다.
    msgs = [(0.0, (0.0, 0.0, 1.0)), (1.5, (0.3, 0.0, 1.0))]
    h = positions_to_h_series(DRONE, U0, R, user_position_msgs=msgs)
    assert h.values == pytest.approx((0.5, 0.5, 0.2))
    assert min_user_distance(DRONE, U0, msgs) == pytest.approx(1.2)
    assert min_user_distance(DRONE, U0, None) == pytest.approx(1.5)
