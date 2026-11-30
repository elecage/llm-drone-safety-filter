"""radius_maps — r(c) 사상 성질 (ADR-0051 D14)."""

from __future__ import annotations

import pytest

from scenario_params.radius_maps import (
    RADIUS_MAP_NAMES,
    lipschitz,
    matched_dot_c_max,
    radius,
    radius_slope,
)

R_MIN, R_MAX, U_MAX = 0.9, 1.8, 0.5
GRID = [i / 1000 for i in range(1001)]


@pytest.mark.parametrize('name', RADIUS_MAP_NAMES)
def test_endpoints_and_floor(name):
    assert radius(name, 0.0, R_MIN, R_MAX) == pytest.approx(R_MAX)
    assert radius(name, 1.0, R_MIN, R_MAX) == pytest.approx(R_MIN)
    assert all(R_MIN - 1e-12 <= radius(name, c, R_MIN, R_MAX) <= R_MAX + 1e-12 for c in GRID)


@pytest.mark.parametrize('name', RADIUS_MAP_NAMES)
def test_monotone_non_increasing(name):
    rs = [radius(name, c, R_MIN, R_MAX) for c in GRID]
    assert all(b <= a + 1e-12 for a, b in zip(rs, rs[1:]))


@pytest.mark.parametrize('name', RADIUS_MAP_NAMES)
def test_slope_matches_finite_difference_and_lipschitz(name):
    L = lipschitz(name, R_MIN, R_MAX)
    for c in GRID[1:-1]:
        s = radius_slope(name, c, R_MIN, R_MAX)
        assert abs(s) <= L + 1e-9
        if name == 'deadband' and abs(c - 0.3) < 2e-3 or name == 'deadband' and abs(c - 0.7) < 2e-3:
            continue  # 꺾이는 점
        h = 1e-6
        fd = (radius(name, c + h, R_MIN, R_MAX) - radius(name, c - h, R_MIN, R_MAX)) / (2 * h)
        assert s == pytest.approx(fd, abs=1e-4)
    # L_r 는 실제 최대 기울기와 같다(상한이 느슨하지 않음)
    assert max(abs(radius_slope(name, c, R_MIN, R_MAX)) for c in GRID) == pytest.approx(L, rel=1e-3)


def test_affine_minimises_lipschitz():
    # 명제 R1: 끝점이 같은 단조 사상 중 affine 의 L_r 이 최소.
    la = lipschitz('affine', R_MIN, R_MAX)
    assert la == pytest.approx(R_MAX - R_MIN)
    assert all(lipschitz(n, R_MIN, R_MAX) >= la - 1e-12 for n in RADIUS_MAP_NAMES)


def test_matched_rate():
    assert matched_dot_c_max('affine', R_MIN, R_MAX, U_MAX) == pytest.approx(0.5 / 0.9)
    assert matched_dot_c_max('pow-eager', R_MIN, R_MAX, U_MAX) == pytest.approx(0.5 / 1.8)
    # ADR-0051 D25 — 집행 반경 변화율이 (1 + β) 배라 등호 dot_c_max 도 1/(1 + β) 배.
    assert matched_dot_c_max('affine', R_MIN, R_MAX, U_MAX, 1 / 6) == pytest.approx(0.5 / (7 / 6 * 0.9))
    assert matched_dot_c_max('pow-eager', R_MIN, R_MAX, U_MAX, 1 / 6) == pytest.approx(0.5 / (7 / 6 * 1.8))


def test_unknown_map():
    with pytest.raises(ValueError):
        radius('step', 0.5, R_MIN, R_MAX)
