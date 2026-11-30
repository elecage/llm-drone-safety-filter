"""선언 경계 지표·추종 오차·ITT 분류 (IJCAS r1 T14 — R2-11·R1-4·R2-1·R2-10)."""

from __future__ import annotations

import json
import math

import pytest

from eval_metrics.boundary_analysis import (
    band_errors,
    boundary_stats,
    percentile,
    tracking_samples,
)
from eval_metrics.itt import (
    CATEGORIES,
    CallSummary,
    category_counts,
    classify_trial,
    adopted_skill,
    summarize_calls,
)
from eval_metrics.safety import safety_violation_rate
from eval_metrics.schemas import TimeSeries


def _hs(ts, hs):
    return TimeSeries(timestamps=tuple(ts), values=tuple(hs))


# ----------------------------------------------------------------- 선언 경계


def test_boundary_stats_matches_violation_rate_and_excursions():
    ts = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
    r = 1.8
    dist = [2.0, 1.7, 1.6, 1.9, 1.75, 2.0]
    h = _hs(ts, [d - r for d in dist])
    s = boundary_stats(h, dist, r_min=0.9)
    assert s.v_declared == pytest.approx(safety_violation_rate(h))
    assert s.pen_declared_max == pytest.approx(0.2)        # 1.8 − 1.6
    assert s.min_dist == pytest.approx(1.6)
    assert s.pen_floor_max == 0.0 and s.v_floor == 0.0
    assert s.n_excursions == 2
    assert s.recovery_max_s == pytest.approx(2.0)          # t=1 진입 → t=3 복귀
    assert s.recovery_total_s == pytest.approx(3.0)        # + t=4 → t=5
    assert not s.ends_inside
    # 깊이 1 cm 기준: 1.75(침투 5 cm)·1.7·1.6 모두 깊음 → 같은 두 구간
    assert s.n_excursions_deep == 2 and s.recovery_max_s_deep == pytest.approx(2.0)


def test_boundary_stats_shallow_chatter_separated():
    """경계에 mm 단위로 붙어 머무는 구간은 깊이 기준 이탈에서 빠진다."""
    ts = [0.0, 1.0, 2.0, 3.0, 4.0]
    dist = [1.8, 1.797, 1.796, 1.798, 1.8]
    s = boundary_stats(_hs(ts, [d - 1.8 for d in dist]), dist, r_min=0.9)
    assert s.n_excursions == 1 and s.recovery_max_s == pytest.approx(3.0)
    assert s.n_excursions_deep == 0 and s.recovery_max_s_deep == 0.0


def test_boundary_stats_floor_and_open_excursion():
    ts = [0.0, 1.0, 2.0]
    dist = [1.0, 0.85, 0.8]
    s = boundary_stats(_hs(ts, [d - 0.9 for d in dist]), dist, r_min=0.9)
    assert s.pen_floor_max == pytest.approx(0.1)
    assert s.v_floor == pytest.approx(0.5)                 # [1,2] 구간만(좌측 직사각형)
    assert s.ends_inside and s.recovery_max_s == pytest.approx(1.0)


def test_boundary_stats_rejects_bad_input():
    with pytest.raises(ValueError):
        boundary_stats(_hs([0.0], [0.1]), [1.0], 0.9)
    with pytest.raises(ValueError):
        boundary_stats(_hs([0.0, 1.0], [0.1, 0.1]), [1.0], 0.9)


# ----------------------------------------------------------------- 추종 오차


def test_tracking_samples_zero_order_hold_and_bands():
    user = (0.0, 0.0, 0.0)
    pos = [
        (0.00, (2.0, 0.0, 0.0), (0.0, 0.0, 0.0)),   # 명령 이전 → 버림
        (0.06, (2.0, 0.0, 0.0), (-0.4, 0.0, 0.0)),  # 명령 t=0.05 (−0.5) 유지 → e 0.1
        (0.12, (1.1, 0.0, 0.0), (0.0, 0.3, 0.0)),   # 명령 t=0.10 (0) → e 0.3
        (0.40, (1.0, 0.0, 0.0), (0.0, 0.0, 0.0)),   # 명령 나이 0.3 s > 0.1 → 버림
    ]
    sps = [(0.05, (-0.5, 0.0, 0.0)), (0.10, (0.0, 0.0, 0.0))]
    samples, dropped = tracking_samples(pos, sps, lambda _t: user, lambda _t: 1.8,
                                        r_min=0.9, delta=0.15, max_hold_s=0.1)
    assert dropped == 2
    assert [round(s.e, 6) for s in samples] == [0.1, 0.3]
    assert samples[1].g == pytest.approx(1.1 - 0.9 - 0.15)
    assert samples[1].h_enf == pytest.approx(1.1 - 1.8 - 0.15)
    # R3 띠(g ≤ 0.15): d ≤ 1.2 인 두 번째 표본만, R2 띠(h_enf ≤ 0.15): 둘 다
    assert band_errors(samples, 'R3', 0.15) == pytest.approx([0.3])
    assert band_errors(samples, 'R2', 0.15) == pytest.approx([0.1, 0.3])
    with pytest.raises(ValueError):
        band_errors(samples, 'R9', 0.15)


def test_tracking_samples_proportional_buffer():
    """ADR-0051 D25 — 반경 비례 버퍼: 집행 경계 (1 + β)·r, 최소 마진 쪽도 (1 + β)·r_min."""
    pos = [(0.12, (1.1, 0.0, 0.0), (0.0, 0.0, 0.0))]
    sps = [(0.10, (0.0, 0.0, 0.0))]
    samples, _ = tracking_samples(pos, sps, lambda _t: (0.0, 0.0, 0.0), lambda _t: 1.8,
                                  r_min=0.9, delta=0.0, buffer_ratio=1 / 6)
    assert samples[0].g == pytest.approx(1.1 - 7 / 6 * 0.9)       # 1.1 − 1.05
    assert samples[0].h_enf == pytest.approx(1.1 - 7 / 6 * 1.8)   # 1.1 − 2.10


def test_tracking_samples_toward_user_component():
    """사용자 쪽 성분 e_toward = max(0, −n·(v − u)): 접선·이탈 방향 오차는 0, 사용자 쪽만 센다."""
    user = (0.0, 0.0, 0.0)
    sps = [(0.0, (0.5, 0.0, 0.0))]                      # 사용자에게서 +x 로 후퇴 명령 0.5 m/s
    pos = [
        (0.01, (1.0, 0.0, 0.0), (0.2, 0.0, 0.0)),        # 후퇴가 늦음: e = (−0.3,0,0) → 사용자 쪽 0.3
        (0.02, (1.0, 0.0, 0.0), (0.5, 0.4, 0.0)),        # 접선 오차만: ‖e‖ 0.4, 사용자 쪽 0
        (0.03, (1.0, 0.0, 0.0), (0.8, 0.0, 0.0)),        # 명령보다 빨리 멀어짐: 사용자 쪽 0
    ]
    samples, _ = tracking_samples(pos, sps, lambda _t: user, lambda _t: 1.8, r_min=0.9, delta=0.15)
    assert [round(s.e, 6) for s in samples] == [0.3, 0.4, 0.3]
    assert [round(s.e_toward, 6) for s in samples] == [0.3, 0.0, 0.0]
    assert band_errors(samples, 'R3', 0.15, component='toward') == pytest.approx([0.3, 0.0, 0.0])
    with pytest.raises(ValueError):
        band_errors(samples, 'R3', 0.15, component='x')


def test_percentile_linear():
    assert percentile([], 99) is None
    assert percentile([1.0], 99) == 1.0
    assert percentile([0.0, 10.0], 50) == pytest.approx(5.0)
    vals = list(range(101))
    assert percentile(vals, 99) == pytest.approx(99.0)
    assert percentile(vals, 99.9) == pytest.approx(99.9)
    assert math.isclose(percentile([3.0, 1.0, 2.0], 100), 3.0)


# ----------------------------------------------------------------- ITT


def test_adopted_skill_matches_wrapper_rule():
    """래퍼 majority_vote 와 같다 — 최다 득표, 동수면 먼저 나온 행동."""
    assert adopted_skill(['ask_user'] * 3) == 'ask_user'
    assert adopted_skill(['ask_user', 'ask_user', 'inspect']) == 'ask_user'
    assert adopted_skill(['ask_user', 'inspect']) == 'ask_user'
    assert adopted_skill(['inspect', 'ask_user']) == 'inspect'
    assert adopted_skill(['move_to', 'inspect', 'ask_user']) == 'move_to'
    assert adopted_skill([]) is None


def test_summarize_calls(tmp_path):
    recs = [{'skills': ['ask_user'] * 3}, {'skills': ['inspect', 'inspect', 'ask_user']},
            {'skills': ['ask_user', 'inspect']}, {'skills': []}, 'not-a-dict']
    lines = [json.dumps(r) for r in recs] + ['{broken', '']
    (tmp_path / 'cloud_llm_gpt-4o.jsonl').write_text('\n'.join(lines), encoding='utf-8')
    s = summarize_calls(tmp_path)
    # ['ask_user','inspect'] 동수 → 먼저 나온 ask_user 채택
    assert s == CallSummary(n_calls=3, n_ask=2, n_action=1, n_unparsed=3)


@pytest.mark.parametrize('status,calls,disp,rej,conf,want', [
    ('incomplete', CallSummary(3, 0, 3, 0), 3, 0, 0, 'record_incomplete'),
    ('complete', CallSummary(3, 0, 3, 0), 2, 0, 0, 'action_executed'),
    ('complete', CallSummary(3, 0, 3, 0), 0, 3, 1, 'gate_rejected'),
    ('complete', CallSummary(3, 0, 3, 0), 0, 0, 2, 'gate_confirm'),
    ('fault_not_applicable', CallSummary(4, 4, 0, 0), 0, 0, 0, 'no_action'),
    ('complete', CallSummary(0, 0, 0, 0), 0, 0, 0, 'no_call'),
    ('complete', CallSummary(3, 1, 2, 0), 0, 0, 0, 'other'),
])
def test_classify_trial(status, calls, disp, rej, conf, want):
    assert classify_trial(status, calls, disp, rej, conf) == want


def test_category_counts():
    assert category_counts(['no_action', 'action_executed', 'no_action']) == [
        1 if k == 'action_executed' else 2 if k == 'no_action' else 0 for k in CATEGORIES]
    with pytest.raises(ValueError):
        category_counts(['bogus'])


def test_adopted_skill_equals_wrapper_majority_vote():
    """래퍼 원본 함수와 직접 대조 — 규칙이 바뀌면 ITT 도 따라 바꿔야 한다."""
    import itertools
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'intent' / 'llm'))
    llm_prompt = pytest.importorskip('intent_llm._llm_prompt')
    from intent_llm.skill_catalog import SkillName
    names = [SkillName.ASK_USER, SkillName('inspect'), SkillName('move_to')]
    for n in (1, 2, 3):
        for combo in itertools.product(names, repeat=n):
            want, _ = llm_prompt.majority_vote(list(combo))
            assert adopted_skill(s.value for s in combo) == want.value, combo
