"""반사실 신뢰도 재생 (ADR-0051 D13 (가))."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'intent' / 'confidence'))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'sim' / 'scenario_params'))

from intent_confidence.estimator import GInputs, compute_g, rate_limit_step  # noqa: E402

from eval_metrics.counterfactual import (  # noqa: E402
    r_bar_from_c,
    replay_c_tilde,
    replay_max_abs_error,
)

DOT_C_MAX = 0.556
DT_NS = 100_000_000  # 10 Hz


def _reports(s1_seq, reason_seq, s2=1.0):
    """추정기 tick 을 그대로 흉내 내 보고 열을 만든다(기록 c_tilde 포함)."""
    reps, c = [], 0.0
    for i, (s1, reason) in enumerate(zip(s1_seq, reason_seq)):
        absent = reason not in ('ok', 'latched')
        g = compute_g(GInputs(s1=0.0 if absent else s1, s2=s2, s3=0.5, s1_absent=absent,
                              s2_absent=False, s3_absent=False, s3_structural=True))
        prev = c
        c = g if i == 0 else rate_limit_step(g, c, DT_NS * 1e-9, DOT_C_MAX)
        reps.append({'stamp_ns': i * DT_NS, 's1': 0.0 if absent else s1, 's2': s2, 's3': 0.5,
                     's1_absent': absent, 's2_absent': False, 's3_absent': False,
                     's3_structural': True, 's1_reason': reason, 'c_tilde': c,
                     'c_tilde_prev': prev, 'dot_c_max': DOT_C_MAX})
    return reps


REPS = _reports([0.0] * 20 + [1.0] * 40, ['no_detections'] * 20 + ['ok'] + ['latched'] * 39)


def test_identity_replay_matches_recorded():
    assert replay_max_abs_error(REPS) == pytest.approx(0.0, abs=1e-12)


def test_target_replaces_grounded_s1_only():
    out = replay_c_tilde(REPS, 0.3)
    assert all(c == pytest.approx(0.0) for _, c in out[:20])  # 비접지 구간 그대로
    assert out[-1][1] == pytest.approx(0.3, abs=1e-9)       # 접지 후 목표로 수렴
    # 변화율 제한: 한 tick 증가량 <= dot_c_max * dt
    for (_, a), (_, b) in zip(out, out[1:]):
        assert b - a <= DOT_C_MAX * 0.1 + 1e-12


def test_rbar_monotone_in_target():
    rb = [r_bar_from_c(replay_c_tilde(REPS, s), 0.9, 1.8) for s in (0.1, 0.3, 0.6, 1.0)]
    assert rb == sorted(rb, reverse=True)
    assert 0.9 <= rb[-1] < rb[0] <= 1.8


def test_s2_multiplies_target():
    reps = _reports([0.0] * 5 + [1.0] * 60, ['no_detections'] * 5 + ['ok'] * 60, s2=0.5)
    assert replay_c_tilde(reps, 0.6)[-1][1] == pytest.approx(0.3, abs=1e-9)


def test_empty_rejected():
    with pytest.raises(ValueError):
        replay_c_tilde([], 0.3)


def test_rate_override_slows_rise():
    fast = replay_c_tilde(REPS, 1.0)
    slow = replay_c_tilde(REPS, 1.0, dot_c_max=DOT_C_MAX / 2)
    k = next(i for i, (_, c) in enumerate(fast) if c > 0.5)
    assert slow[k][1] < fast[k][1]


def test_rbar_map_choice():
    out = replay_c_tilde(REPS, 0.5)
    ra = r_bar_from_c(out, 0.9, 1.8, 'affine')
    rh = r_bar_from_c(out, 0.9, 1.8, 'pow-hold')   # 1 - c^2 >= 1 - c → 넓게 유지
    re_ = r_bar_from_c(out, 0.9, 1.8, 'pow-eager')  # (1-c)^2 <= 1 - c → 좁게
    assert re_ < ra < rh
