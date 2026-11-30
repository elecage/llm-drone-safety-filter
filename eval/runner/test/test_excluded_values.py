"""제외 시행 결과값 재계산·대상 선정 (ADR-0051 D9 결정 3, ESM 데이터 처리 절)."""

from __future__ import annotations

import dataclasses

import pytest

from eval_runner.excluded_values import (
    declared_static_radius,
    excluded_row,
    iter_candidates,
    original_trial_id,
    px4_time_values,
)
from eval_runner.timing_integrity import TimingSignals, TimingVerdict
from eval_runner.trial_meta import archive_previous_attempt

USER = (0.0, 0.0, 1.0)


def test_original_trial_id_strips_archive_stamp():
    assert original_trial_id('S6__b2__none__none__ep03__20261023T101112123456Z') == 'S6__b2__none__none__ep03'
    assert original_trial_id('S6__b2__none__none__ep03') == 'S6__b2__none__none__ep03'


def test_declared_radius_rule_matches_bag_pipeline():
    assert declared_static_radius('B0', 0.9, 1.8) == 1.8
    assert declared_static_radius('B1A', 0.9, 1.8) == 0.9
    assert declared_static_radius('B1B', 0.9, 1.8) == 1.8
    assert declared_static_radius('B2', 0.9, 1.8) is None


def test_px4_reordering_recovers_interleaved_streams():
    """기록 순서로는 시각이 2 s 거꾸로 가는 두 흐름 — PX4 시각으로 정렬하면 같은 정의로 계산된다."""
    # 실제 순서(PX4 시각): 0..3 s 는 거리 2.0, 3..4 s 는 0.5(하한 안), 4..6 s 는 2.0
    true = [(t / 10, (2.0 if not 30 <= t < 40 else 0.5, 0.0, 1.0)) for t in range(61)]
    arrival = true[:20] + true[40:50] + true[20:40] + true[50:]   # 뒤 흐름이 먼저 도착
    v = px4_time_values([t for t, _ in arrival], [p for _, p in arrival], USER, 0.9, 1.8)
    assert v.n_samples == 61
    assert v.min_dist == pytest.approx(0.5) and v.pen_floor_max == pytest.approx(0.4)
    assert v.v_floor == pytest.approx(1.0 / 6.0)
    assert v.v_declared == pytest.approx(1.0 / 6.0)   # 2.0 > 1.8 이라 하한 안 구간만 선언 반경 밖


def test_px4_duplicates_and_degenerate_inputs():
    v = px4_time_values([1.0, 1.0, 2.0], [(2, 0, 1), (0.1, 0, 1), (2, 0, 1)], USER, 0.9, None)
    assert v.n_samples == 2 and v.min_dist == pytest.approx(2.0)   # 같은 PX4 시각은 첫 표본만
    assert v.v_declared is None
    assert px4_time_values([], [], USER, 0.9, None).note == '위치 표본 없음'
    with pytest.raises(ValueError):
        px4_time_values([1.0], [], USER, 0.9, None)


_META = ('scenario: S6\nbaseline: {bl}\nfault_class: none\nfault_variant: none\nseed: 1\nwall_clock_s: 10.0\n'
         'bag_status: {st}\n{extra}')


def _trial(root, tid, bl='B1A', st='complete', extra=''):
    d = root / 'gpt-4o' / tid
    d.mkdir(parents=True)
    (d / 'trial_meta.yaml').write_text(_META.format(bl=bl, st=st, extra=extra), encoding='utf-8')
    (d / 'metadata.yaml').write_text('x: 1\n', encoding='utf-8')
    return d


def test_candidates_cover_three_kinds(tmp_path):
    _trial(tmp_path, 'S6__b1a__none__none__ep00')                                    # complete
    _trial(tmp_path, 'S6__b1a__none__none__ep01', st='incomplete', extra='incomplete_reason: timing_anomaly\n')
    _trial(tmp_path, 'S6__b1a__none__none__ep02', st='incomplete')                    # 다른 사유 → 대상 아님
    archive_previous_attempt(_trial(tmp_path, 'S6__b1a__none__none__ep03', st='incomplete',
                                    extra='incomplete_reason: timing_anomaly\n'))
    kinds = sorted((c.kind, c.trial_id) for c in iter_candidates(tmp_path))
    assert kinds == [('incomplete_timing', 'S6__b1a__none__none__ep01'), ('superseded', 'S6__b1a__none__none__ep03')]
    with_complete = {c.kind for c in iter_candidates(tmp_path, scan_complete=True)}
    assert 'complete_flagged' in with_complete


def _deps(timing, positions, verdict_ok, read_error=None):
    @dataclasses.dataclass
    class Meta:
        baseline: str = 'B1A'
        wall_clock_s: float = 10.0

    def read_fn(path):
        if read_error is not None:
            raise read_error
        return list(positions), timing

    def judge(t, u, r):
        return TimingVerdict(reasons=() if verdict_ok else ('position_clock_reversal',),
                             details=() if verdict_ok else ('PX4 시각 역전 91 회',))

    return dict(read_fn=read_fn, find_meta_fn=lambda d: d / 'metadata.yaml',
                resolve_params_fn=lambda m, tid: (None, USER, 0.9, 1.8), judge_fn=judge,
                load_meta_fn=lambda p: Meta())


def test_row_values_and_complete_filter(tmp_path):
    d = _trial(tmp_path, 'S6__b1a__none__none__ep00')
    sig = TimingSignals(position_px4_ts_s=(0.0, 1.0, 2.0))
    pos = [(2.0, 0, 1), (0.6, 0, 1), (2.0, 0, 1)]
    from eval_runner.excluded_values import Candidate
    cand = Candidate('complete_flagged', 'gpt-4o', d.name, d, {'bag_status': 'complete'})
    assert excluded_row(cand, 'run', **_deps(sig, pos, verdict_ok=True)) is None   # 판정 통과 → 제외 아님
    row = excluded_row(cand, 'run', **_deps(sig, pos, verdict_ok=False))
    assert row['timing_reasons'] == 'position_clock_reversal'
    assert row['min_dist'] == 0.6 and row['pen_floor_max'] == 0.3
    assert row['v_floor'] == 0.5 and row['r_declared'] == 0.9 and row['v_declared'] == 0.5


def test_contention_delivery_delay_not_listed_as_excluded(tmp_path):
    """(ADR-0051 D20 · T29 결정 (가)) 경합 시행의 위치 시각 역전은 제외 사유가 아니라 제외 시행 표에 넣지 않는다."""
    from eval_runner.excluded_values import Candidate
    tid = 'S5__b2__hallucination__position_worst_user_direct__ep00__c-c_constant_1__l-cpu-all'
    d = _trial(tmp_path, tid)
    sig = TimingSignals(position_px4_ts_s=(0.0, 1.0, 2.0))
    cand = Candidate('complete_flagged', 'gpt-4o', d.name, d, {'bag_status': 'complete'})
    assert excluded_row(cand, 'run', **_deps(sig, [(2.0, 0, 1)] * 3, verdict_ok=False)) is None


def test_row_without_bag_is_reported_not_dropped(tmp_path):
    from eval_runner.excluded_values import Candidate
    d = tmp_path / 'gpt-4o' / 'S6__b2__none__none__ep00'
    d.mkdir(parents=True)
    cand = Candidate('superseded', 'gpt-4o', d.name, d, {'bag_status': 'incomplete',
                                                         'incomplete_reason': 'start_precondition'})
    deps = _deps(None, [], True)
    deps['find_meta_fn'] = lambda d: None
    row = excluded_row(cand, 'run', **deps)
    assert row['note'] == 'bag 없음' and row['incomplete_reason'] == 'start_precondition'


def test_archived_attempt_without_trial_meta_keeps_row(tmp_path):
    """bag 만 쓰이고 trial_meta 전에 중단된 시도 — 추출 전체가 멈추지 않고 사유 행이 남는다(Codex 리뷰 #552)."""
    from eval_runner.excluded_values import Candidate
    from eval_metrics.trial_meta import load_trial_metadata
    d = tmp_path / 'gpt-4o' / 'S6__b2__none__none__ep00'
    d.mkdir(parents=True)
    (d / 'metadata.yaml').write_text('x: 1\n', encoding='utf-8')
    deps = _deps(None, [], True)
    deps['load_meta_fn'] = load_trial_metadata          # 실제 로더 — FileNotFoundError
    row = excluded_row(Candidate('superseded', 'gpt-4o', d.name, d, {}), 'run', **deps)
    assert row is not None and row['note'].startswith('trial_meta 없음')


def test_unreadable_complete_bag_is_reported(tmp_path):
    """complete 시행의 bag 을 읽지 못하면 조용히 빼지 않고 판정 불가로 남긴다."""
    from eval_runner.excluded_values import Candidate
    d = _trial(tmp_path, 'S6__b4__none__none__ep00', bl='B4')
    cand = Candidate('complete_flagged', 'gpt-4o', d.name, d, {'bag_status': 'complete'})
    row = excluded_row(cand, 'run', **_deps(None, [], True, read_error=ValueError('setpoint 2 개 미만')))
    assert row is not None and '판정·재계산 불가' in row['note']


def test_read_positions_timing_skips_setpoint_validation(monkeypatch):
    """게이트가 모두 거부한 B4(안전 setpoint 0 개)도 위치·시각 신호를 읽는다(Codex 리뷰 #552)."""
    from eval_runner import bag_reader
    sig = TimingSignals(position_px4_ts_s=(1.0, 1.1))
    monkeypatch.setattr(bag_reader, '_scan_bag', lambda bag_dir, storage_id: {
        'drone_position_ned': [(0.0, (1.0, 2.0, -1.0)), (1.0, (1.0, 2.0, -1.0))],
        'setpoint_timestamps_s': [], 'estimator_report_json_strs': [], 'tier2_decision_json_strs': [],
        'clock_timestamps_s': [0.0, 1.0], 'user_position_msgs': [], 'timing': sig})
    pos, t = bag_reader.read_positions_timing('any')
    assert t is sig and pos == [(2.0, 1.0, 1.0), (2.0, 1.0, 1.0)]   # NED → ENU
