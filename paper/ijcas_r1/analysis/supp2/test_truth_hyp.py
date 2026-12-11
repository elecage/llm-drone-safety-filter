# -*- coding: utf-8 -*-
"""truth_hyp(참값 기준 따름정리 5 가정 판정)의 순수 함수 시험. 실행: .venv/bin/python -m pytest -q <이 파일>"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import truth_hyp as TH  # noqa: E402


def test_conditions_match_corollary():
    # ε 0.15 · ē 0.33 · 정지 사용자 · β 0.35: 후퇴 0.33 + 2ε²u/r² (0.0278) = 0.358 ≤ 0.5, 버퍼 w/γ = (0.4967 + 0.6)/4 = 0.274 ≤ 0.315
    # (2026-12-06 모의 재심사 16 회차 새 M1: 후퇴 조건의 방향 항은 이차 2ε²u_max/r_min², w 의 방향 항은 선형 그대로)
    ret, buf, bound = TH.conditions(0.15, 0.33, 0.0, 0.35)
    assert ret and buf
    assert bound == pytest.approx(1.215 - (0.33 + 2 * 0.15 * 0.5 / 0.9 + 4.0 * 0.15) / 4.0)
    ret, _, _ = TH.conditions(0.15, 0.47, 0.0, 0.35)
    assert ret  # 0.47 + 0.0278 = 0.498 ≤ 0.5 (종전 선형 항이면 0.637 로 깨짐)
    ret, _, _ = TH.conditions(0.15, 0.48, 0.0, 0.35)
    assert not ret  # 0.48 + 0.0278 = 0.508 > 0.5
    _, buf, _ = TH.conditions(0.15, 0.33, 0.0, 1 / 6)
    assert not buf


def test_true_velocity_central_difference():
    st = [0.0, 0.1, 0.2, 0.3]
    loc = [(0.0, 0.0, 0.0), (0.05, 0.0, 0.0), (0.10, 0.0, 0.0), (0.15, 0.0, 0.0)]
    v = TH.true_velocity(st, loc)
    assert all(x[0] == pytest.approx(0.5) for x in v)


def _trial(dist_fn, n=40, cmd=(0.0, 0.0, 0.0), est_off=0.0):
    """사용자 (0,0,0) 정지, 기체가 x 축 위 dist_fn(t) 에 있는 합성 시행. 참값 50 Hz · 명령 20 Hz · PX4 50 Hz."""
    g_stamp = [i * 0.02 for i in range(n * 3)]
    g_rec = list(g_stamp)
    g_loc = [(dist_fn(t), 0.0, 0.0) for t in g_stamp]
    px4 = [(t, t, t, (dist_fn(t) + est_off, 0.0, 0.0)) for t in g_stamp]
    sp = [(0.05 * k + 0.01, cmd) for k in range(1, int(g_stamp[-1] / 0.05))]
    return px4, g_rec, g_stamp, g_loc, sp


def test_far_trial_never_enters_band():
    px4, g_rec, g_stamp, g_loc, sp = _trial(lambda t: 2.0)
    out = TH.judge(px4, g_rec, g_stamp, g_loc, sp, lambda t: (0.0, 0.0, 0.0), 0.9, 0.35, 0.0, 0.0, 0.0, [], 2.0)
    assert out['entered_band_tb'] == 0 and out['verdict_tb'] == 1 and out['h7_tb'] == ''


def test_truth_band_detected_when_estimate_is_outside():
    # 참값 1.30 m(띠 안: g = 1.30 − 1.215 = 0.085), 추정은 0.2 m 바깥(1.50 m) — 종전 추정 띠로는 띠 밖
    px4, g_rec, g_stamp, g_loc, sp = _trial(lambda t: 1.30, est_off=0.2)
    out = TH.judge(px4, g_rec, g_stamp, g_loc, sp, lambda t: (0.0, 0.0, 0.0), 0.9, 0.35, 0.0, 0.0, 0.0, [], 1.30)
    assert out['entered_band_tb'] == 1
    assert out['eps_raw_tb'] == pytest.approx(0.2)
    # ε 0.2 · ē 0 → 버퍼 w/γ = (0.2·1/0.9 + 0.8)/4 = 0.256 ≤ 0.315, 후퇴 0.111 ≤ 0.5
    assert out['h7_tb'] == 1 and out['h8_tb'] == 1 and out['bound_held_tb'] == 1


def test_hold_after_first_command_breaks_delivery():
    px4, g_rec, g_stamp, g_loc, sp = _trial(lambda t: 2.0)
    out = TH.judge(px4, g_rec, g_stamp, g_loc, sp, lambda t: (0.0, 0.0, 0.0), 0.9, 0.35, 0.0, 0.0, 0.0,
                   [1.0, 1.1], 2.0)
    assert out['h9_delivery_tb'] == 0 and out['verdict_tb'] == 0


def test_tracking_error_uses_true_velocity_in_band():
    # 참값이 띠 안에서 0.2 m/s 로 사용자에게 다가가는데 명령은 0 → ē ≈ 0.2
    px4, g_rec, g_stamp, g_loc, sp = _trial(lambda t: 1.32 - 0.2 * t, n=10)
    out = TH.judge(px4, g_rec, g_stamp, g_loc, sp, lambda t: (0.0, 0.0, 0.0), 0.9, 0.35, 0.0, 0.0, 0.0, [], 1.2)
    assert out['e_bar_tb'] == pytest.approx(0.2, abs=1e-6)
