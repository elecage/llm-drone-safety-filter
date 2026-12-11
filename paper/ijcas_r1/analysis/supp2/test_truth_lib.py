# -*- coding: utf-8 -*-
"""truth_lib 순수 함수 시험 (ADR-0051 D35). 실행: .venv/bin/python -m pytest paper/ijcas_r1/analysis/supp2"""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import truth_lib as L  # noqa: E402


def test_world_to_local_matches_tier1_convention():
    # 거실: user world (0, 1.5, 1.1) − spawn (0.5, −0.5, 0.15) = tier1 user local (−0.5, 2.0, 0.95)
    assert L.world_to_local((0.0, 1.5, 1.1), (0.5, -0.5, 0.15)) == pytest.approx((-0.5, 2.0, 0.95))


def test_interp_and_gaps():
    ts = [0.0, 0.02, 0.04, 0.5]
    vs = [(0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0)]
    assert L.interp_at(ts, vs, 0.01) == pytest.approx((0.5, 0, 0))
    assert L.interp_at(ts, vs, 0.02) == (1, 0, 0)
    assert L.interp_at(ts, vs, 0.3) is None          # 간격 0.46 s > 0.1
    assert L.interp_at(ts, vs, -0.1) is None and L.interp_at(ts, vs, 0.6) is None


def test_arrival_sim_time_lower_and_elapsed():
    rec = [10.00, 10.02, 10.04]
    stamp = [5.00, 5.02, 5.04]
    assert L.arrival_sim_time(rec, stamp, 9.99) is None
    lo, hi = L.arrival_sim_time(rec, stamp, 10.03)
    assert lo == pytest.approx(5.02) and hi == pytest.approx(5.03)


def test_truth_path_excess_removes_rate_and_offset():
    # 실시간 비율 0.9 (기록 시각이 머리표보다 빨리 흐름) + 상수 원점 차 + 표본 하나만 30 ms 늦음
    stamp = [0.02 * k for k in range(200)]
    rec = [100.0 + s / 0.9 for s in stamp]
    rec[50] += 0.03
    exc = L.truth_path_excess(rec, stamp)
    assert min(exc) == pytest.approx(0.0, abs=1e-9)
    assert max(exc) == pytest.approx(0.03, abs=2e-3)
    assert exc.index(max(exc)) == 50


def test_wall_gap_matches_wall_gap_script_geometry():
    # 기수 0(ENU x 축): 상자 반폭 0.235 vs 로터 끝 max(by)+0.128 = 0.235 → 틈 = 2.0 − y − 0.235
    assert L.wall_gap(1.0, 0.0) == pytest.approx(2.0 - 1.0 - 0.235)
    # 45° 회전: 상자 0.235·√2 가 더 큼
    assert L.wall_gap(1.0, math.pi / 4) == pytest.approx(2.0 - 1.0 - 0.235 * math.sqrt(2))


def test_yaw_from_quat():
    q = (0.0, 0.0, math.sin(0.3), math.cos(0.3))  # yaw 0.6 rad
    assert L.yaw_enu_from_quat(*q) == pytest.approx(0.6)


def test_allowed_tracking_error_preregistered_values():
    assert L.allowed_tracking_error('A05') == pytest.approx((0.397, 0.417))
    assert L.allowed_tracking_error('A10') == pytest.approx((0.347, 0.367))
    assert L.allowed_tracking_error('L2') is None


def test_allowed_tracking_error_eps_matches_corollary():
    # eps = 0 · v = 0 → 버퍼 0.6, 후퇴 0.5
    assert L.allowed_tracking_error_eps(0.0, 0.0) == pytest.approx((0.6, 0.5))
    # eps 3 cm · v 0.05 → 버퍼 0.397(사전 등록값과 같다) · 후퇴 0.5 − 0.05 − 2ε²u/r² = 0.449
    # (2026-12-06 모의 재심사 16 회차 새 M1: 후퇴 조건 방향 항이 이차라 사전 등록값 0.417(선형)보다 크다)
    assert L.allowed_tracking_error_eps(0.05, 0.03) == pytest.approx((0.397, 0.449), abs=1e-3)
    # eps 9.4 cm · v 0 → 버퍼 조건 0.12 아래로 떨어진다(실측 ē 0.33 과 맞지 않는 경우)
    ab, ar = L.allowed_tracking_error_eps(0.0, 0.094)
    assert ab == pytest.approx(0.6 - 2 * 0.094 * 0.5 / 0.9 - 4 * 0.094)
    assert ab < 0.13 and ar > 0.39


def test_band_covered_requires_every_band_sample():
    assert L.band_covered(40, 40)
    assert not L.band_covered(40, 39)   # 중계가 끊기거나 명령이 오래 유지돼 접근 도중 표본이 빠짐
    assert not L.band_covered(0, 0)     # 띠 표본 없음 — 접근 구간을 잴 수 없다


def test_verdict_hold_limit_is_gap_condition():
    # 간격 조건 γ T_k ≤ 1, γ = 4 /s → 0.25 s
    assert L.MAX_HOLD_VERDICT_S == pytest.approx(0.25)



def test_px4_clock_kind_wall_sim_unknown():
    stamp = [42.0 + 0.02 * k for k in range(100)]
    rec = [1.795e9 + 0.02 * k for k in range(100)]
    assert L.px4_clock_kind(rec, [r - 0.006 for r in rec], stamp) == 'wall'      # 2026-11-30 스모크 모양
    assert L.px4_clock_kind(rec, [s + 0.01 for s in stamp], stamp) == 'sim'      # lockstep
    assert L.px4_clock_kind(rec, [1000.0 + s for s in stamp], stamp) == 'unknown'
    assert L.px4_clock_kind([], [], stamp) == 'unknown'


def test_wall_to_sim_map_recovers_origin_and_rate_under_late_samples():
    # host 벽시계 = 1.795e9 + 1.002·s + 전달 지연(최소 1 ms, 몇 표본만 늦음) → 사상이 원점 · 속도를 되찾는다
    stamp = [42.0 + 0.02 * k for k in range(300)]
    hw = [1.795e9 + 1.002 * s + 0.001 for s in stamp]
    for i in (10, 120, 250):
        hw[i] += 0.04
    a, k = L.wall_to_sim_map(stamp, hw)
    assert k == pytest.approx(1.002, abs=1e-6)
    for s, w in zip(stamp, hw):
        if w - (a + k * s) < 1e-6:
            assert (w - a) / k == pytest.approx(s, abs=1e-6)
    # 옮긴 시각은 최소 전달 지연(1 ms)만큼 늦게 잡힌다 — 하한선은 그 상수를 구분하지 못한다
    t_true = 1.795e9 + 1.002 * 50.0
    assert (t_true - a) / k == pytest.approx(50.0 - 0.001 / 1.002, abs=1e-6)
    assert L.wall_to_sim_map(stamp[:2], hw[:2]) is None


def test_interp_gap_tolerance_exact_boundary():
    # 정수 ns 머리표에서 정확히 0.1 s 간격은 보간한다(부동소수점 차로 0.1 을 넘게 계산돼도)
    ts = [42.84, 42.84 + 0.1000000001]
    assert L.interp_at(ts, [(0, 0, 0), (1, 0, 0)], 42.89) == pytest.approx((0.5, 0, 0), abs=1e-6)
    assert L.interp_at([0.0, 0.1001], [(0, 0, 0), (1, 0, 0)], 0.05) is None


def test_truth_edge_exempt_bounded():
    # 참값 기록 구간 [10, 70]: 바로 밖 0.2 s 안만 면제, 구간 안 · 멀리 밖은 면제 안 함(중계 도중 영구 끊김 → 판정 막음)
    assert L.truth_edge_exempt(70.1, 10.0, 70.0) and L.truth_edge_exempt(9.85, 10.0, 70.0)
    assert not L.truth_edge_exempt(40.0, 10.0, 70.0)
    assert not L.truth_edge_exempt(70.5, 10.0, 70.0) and not L.truth_edge_exempt(9.0, 10.0, 70.0)
    # 중계가 30 s 에 끊겨 마지막 참값 기록이 30 s 면, 그 뒤 띠 표본 대부분은 면제되지 않는다
    assert sum(L.truth_edge_exempt(30.0 + 0.02 * k, 10.0, 30.0) for k in range(1, 2001)) == 10
