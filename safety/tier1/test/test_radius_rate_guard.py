"""radius_rate_guard — 감소 기울기의 하한·만료 보정 (ADR-0051 D10)."""

from __future__ import annotations

import itertools

import pytest

from tier1_filter.radius_rate_guard import (
    DEFAULT_CONFIDENCE_PERIOD_S,
    DEFAULT_MAX_AGE_FACTOR,
    guard_radius_rate,
)

R_MIN = 0.9
GAMMA = 4.0
T_C = DEFAULT_CONFIDENCE_PERIOD_S  # 0.1 s
KAPPA = min(GAMMA, 1.0 / (DEFAULT_MAX_AGE_FACTOR * T_C))  # 4.0 (gamma 가 결정)


def test_growing_radius_unchanged():
    # 증가 기울기는 바깥으로 밀어내는 안전한 방향 — 만료돼도 그대로.
    assert guard_radius_rate(1.2, 0.5, R_MIN, 0.05, GAMMA) == 0.5
    assert guard_radius_rate(1.2, 0.5, R_MIN, 10.0, GAMMA) == 0.5


def test_shrink_far_from_floor_unchanged():
    # r - r_min = 0.6 m → 하한 -2.4 m/s, 측정 -0.5 m/s 는 그대로.
    assert guard_radius_rate(1.5, -0.5, R_MIN, 0.05, GAMMA) == pytest.approx(-0.5)


def test_shrink_near_floor_limited():
    # r - r_min = 0.02 m → 하한 -gamma * 0.02 = -0.08 m/s.
    out = guard_radius_rate(0.92, -0.5, R_MIN, 0.05, GAMMA)
    assert out == pytest.approx(-GAMMA * 0.02)


def test_at_floor_no_inward_permission():
    # 반경이 r_min 에 도달(신뢰도 1 포화) — 직전 감소 기울기가 남아도 접근 허용 0.
    assert guard_radius_rate(R_MIN, -0.5, R_MIN, 0.05, GAMMA) == 0.0


def test_stale_shrink_expires():
    # 신뢰도 메시지가 1.5 주기 넘게 오지 않으면 감소 기울기 만료.
    assert guard_radius_rate(1.5, -0.5, R_MIN, 1.5 * T_C + 1e-6, GAMMA) == 0.0
    assert guard_radius_rate(1.5, -0.5, R_MIN, 1.5 * T_C - 1e-6, GAMMA) == pytest.approx(-0.5)


def test_large_gamma_uses_hold_horizon():
    # gamma 가 1/(만료 시간) 보다 크면 만료 시간 기준 하한이 결정한다.
    out = guard_radius_rate(0.92, -0.5, R_MIN, 0.0, 20.0)
    assert out == pytest.approx(-0.02 / (DEFAULT_MAX_AGE_FACTOR * T_C))


def test_invalid_arguments():
    with pytest.raises(ValueError):
        guard_radius_rate(1.0, -0.1, R_MIN, 0.0, GAMMA, period_s=0.0)
    with pytest.raises(ValueError):
        guard_radius_rate(1.0, -0.1, R_MIN, 0.0, GAMMA, max_age_factor=0.5)
    with pytest.raises(ValueError):
        guard_radius_rate(1.0, -0.1, R_MIN, 0.0, 0.0)


def test_constraint_never_weaker_than_static_floor():
    # 핵심 성질: 시변 제약 우변 -gamma (d - r - delta) + r_dot 가 정적 최소 마진 제약 우변
    # -gamma (d - r_min - delta) 이상 (모든 d, r, r_dot, age).
    delta = 0.15
    for r, r_dot, age, d in itertools.product(
        (0.9, 0.905, 0.92, 1.0, 1.35, 1.8),
        (-10.0, -0.5, -0.1, 0.0, 0.3),
        (0.0, 0.05, 0.149, 0.2),
        (0.5, 0.9, 1.05, 2.0),
    ):
        out = guard_radius_rate(r, r_dot, R_MIN, age, GAMMA)
        rhs_varying = -GAMMA * (d - r - delta) + out
        rhs_floor = -GAMMA * (d - R_MIN - delta)
        assert rhs_varying >= rhs_floor - 1e-12


def test_predicted_radius_never_below_floor_before_expiry():
    # 만료 전 모든 경과 시간에서 예측 반경 r + r_dot * age >= r_min.
    for r in (0.9, 0.91, 0.95, 1.0, 1.35):
        out = guard_radius_rate(r, -10.0, R_MIN, 0.0, GAMMA)
        for k in range(16):
            age = k * 0.01  # 0 ~ 0.15 s
            assert r + out * age >= R_MIN - 1e-12
