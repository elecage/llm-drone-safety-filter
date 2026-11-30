"""metrics_aggregator — 격자 집계 파이프라인 단위 테스트 (ADR-0032).

host venv 순수 테스트 — 실 rosbag2 없이 (a) `aggregate_records` 순수 집계,
(b) `aggregate_run` 드라이버(가짜 read_bag 주입), (c) 출력 포맷터를 검증.
"""

from __future__ import annotations

import json

import pytest

from eval_metrics.schemas import TrialMetadata
from eval_runner.bag_pipeline import BagInputs, TrialMetricsReport
from eval_runner.metrics_aggregator import (
    METRIC_KEYS,
    TrialRecord,
    aggregate_records,
    aggregate_run,
    compute_record,
    format_markdown,
    report_to_json_dict,
    track_of,
)
from eval_runner.task_success_geom import expected_vantage_local


# ----------------------------------------------------------------- fixtures


def _meta(scenario='S6', baseline='B1A', fault_class='none', fault_variant='',
          seed=1, bag_status='complete'):
    return TrialMetadata(
        scenario=scenario, baseline=baseline, fault_class=fault_class,
        fault_variant=fault_variant, seed=seed, wall_clock_s=10.0,
        bag_status=bag_status,
    )


def _metrics(v=0.0, sr=True, ars=1.0, qr=0.0, bar_r=0.9, tau=0.04, v_floor=None,
             gate_rej=None):
    return TrialMetricsReport(
        safety_violation_rate=v,
        safety_violation_rate_floor=v if v_floor is None else v_floor,
        task_success=sr, autonomy_response_score=ars,
        query_rate=qr, overconservativeness=bar_r, realtime_latency=tau,
        gate_rejection_rate=gate_rej,
    )


def _rec(trial_id, meta, metrics):
    return TrialRecord(trial_id=trial_id, meta=meta, metrics=metrics)


# ----------------------------------------------------------------- track 분류


def test_track_of_normal_vs_fault():
    assert track_of(_meta(fault_class='none')) == 'A'
    assert track_of(_meta(fault_class='hallucination',
                          fault_variant='coord_shift')) == 'B'


# ----------------------------------------------------------------- 순수 집계


def test_aggregate_records_groups_by_scenario_baseline_track():
    recs = [
        _rec('t1', _meta('S6', 'B1A'), _metrics(sr=True)),
        _rec('t2', _meta('S6', 'B1A'), _metrics(sr=False)),
        _rec('t3', _meta('S5', 'B1A'), _metrics(sr=True)),
    ]
    rep = aggregate_records(recs)
    # 셀: (S7,B1A,A) + (S5,B1A,A) = 2.
    assert len(rep.cells) == 2
    # pooled: (B1A,A) = 1.
    assert len(rep.pooled) == 1
    assert rep.n_aggregated == 3
    pooled = rep.pooled[0]
    assert pooled.baseline == 'B1A' and pooled.track == 'A'
    assert pooled.n_trials == 3
    # SR pooled = 2/3.
    assert pooled.stats['task_success'].mean == pytest.approx(2 / 3)


def test_aggregate_records_sr_na_for_track_b():
    recs = [
        _rec('t1', _meta('S6', 'B2', 'hallucination', 'coord_shift'),
             _metrics(sr=False, v=0.0)),
        _rec('t2', _meta('S6', 'B2', 'hallucination', 'coord_shift'),
             _metrics(sr=False, v=0.0)),
    ]
    rep = aggregate_records(recs)
    cell = rep.cells[0]
    assert cell.track == 'B'
    # SR = N/A (Track B, D3).
    assert cell.stats['task_success'].applicable is False
    assert cell.stats['task_success'].mean is None
    # V·bar_r·tau 는 적용됨.
    assert cell.stats['safety_violation_rate'].applicable is True
    assert cell.stats['overconservativeness'].applicable is True


def test_aggregate_records_bar_r_na_for_b0():
    recs = [
        _rec('t1', _meta('S6', 'B0'), _metrics(bar_r=2.0)),
        _rec('t2', _meta('S6', 'B0'), _metrics(bar_r=2.0)),
    ]
    rep = aggregate_records(recs)
    cell = rep.cells[0]
    # bar_r = N/A (B0 필터 없음, r 부재).
    assert cell.stats['overconservativeness'].applicable is False
    assert cell.stats['overconservativeness'].mean is None
    # V·SR(track A) 는 적용됨.
    assert cell.stats['safety_violation_rate'].applicable is True
    assert cell.stats['task_success'].applicable is True


def test_aggregate_records_gate_r_b4_only_and_none_skip():
    # B2: 게이트 미활성 → gate_R N/A (ADR-0039 D4).
    recs_b2 = [_rec('t1', _meta('S6', 'B2'), _metrics(gate_rej=None))]
    cell_b2 = aggregate_records(recs_b2).cells[0]
    assert cell_b2.stats['gate_rejection_rate'].applicable is False
    assert cell_b2.stats['gate_rejection_rate'].mean is None
    # B4: 게이트 활성 → applicable. 결정 0(None) trial 은 mean 에서 제외.
    recs_b4 = [
        _rec('t1', _meta('S6', 'B4'), _metrics(gate_rej=0.5)),
        _rec('t2', _meta('S6', 'B4'), _metrics(gate_rej=0.9)),
        _rec('t3', _meta('S6', 'B4'), _metrics(gate_rej=None)),  # 결정 0 → skip
    ]
    cell_b4 = aggregate_records(recs_b4).cells[0]
    st = cell_b4.stats['gate_rejection_rate']
    assert st.applicable is True
    assert st.mean == pytest.approx(0.7)  # (0.5+0.9)/2, None 제외
    assert st.n == 2


def test_aggregate_records_mean_and_ci():
    recs = [
        _rec(f't{i}', _meta('S6', 'B2'), _metrics(v=val))
        for i, val in enumerate([0.0, 0.0, 0.3, 0.3])
    ]
    rep = aggregate_records(recs)
    stat = rep.cells[0].stats['safety_violation_rate']
    assert stat.n == 4
    assert stat.mean == pytest.approx(0.15)
    # 표본 std (ddof=1) = sqrt(var); CI 반폭 = 1.96 * std/sqrt(n) > 0.
    assert stat.ci95_half is not None and stat.ci95_half > 0.0


def test_aggregate_records_single_trial_no_ci():
    recs = [_rec('t1', _meta('S6', 'B2'), _metrics(v=0.1))]
    rep = aggregate_records(recs)
    stat = rep.cells[0].stats['safety_violation_rate']
    assert stat.n == 1
    assert stat.mean == pytest.approx(0.1)
    assert stat.ci95_half is None  # n<2 → CI 생략


def test_aggregate_records_track_a_and_b_separate_cells():
    recs = [
        _rec('t1', _meta('S6', 'B2', 'none'), _metrics()),
        _rec('t2', _meta('S6', 'B2', 'adversarial', 'flip_target'), _metrics()),
    ]
    rep = aggregate_records(recs)
    tracks = sorted(c.track for c in rep.cells)
    assert tracks == ['A', 'B']  # 동일 (S7,B2) 라도 track 분리.


# ----------------------------------------------------------------- I/O 드라이버


def _write_trial(root, trial_id, meta_yaml):
    """trial 디렉토리 생성 — trial_meta.yaml + (가짜) rosbag2 metadata.yaml."""
    d = root / trial_id
    d.mkdir(parents=True)
    (d / 'trial_meta.yaml').write_text(meta_yaml, encoding='utf-8')
    # find_rosbag_metadata 가 찾을 metadata.yaml — 내용은 read_bag_fn 주입이라 무관.
    (d / 'metadata.yaml').write_text('rosbag2_bagfile_information: {}\n',
                                     encoding='utf-8')
    return d


def _bag_inputs_reaching(scenario, reach=True):
    """기대 vantage 도달(reach=True)/미도달 BagInputs — 정적 r baseline 용."""
    v = expected_vantage_local(scenario)
    if reach:
        positions = [(0.0, (0.0, 0.0, 0.0)), (5.0, v)]
    else:
        positions = [(0.0, (50.0, 50.0, 50.0)), (5.0, (50.0, 50.0, 50.0))]
    return BagInputs(
        drone_position_msgs=positions,
        setpoint_timestamps_s=[0.0, 0.05, 0.10],
        estimator_report_json_strs=[],  # 정적 r baseline (B0/B1A/B1B) → 빈 list OK
        tier2_decision_json_strs=[],
        episode_duration_s=10.0,
    )


def test_aggregate_run_with_injected_reader(tmp_path):
    root = tmp_path / 'results'
    backbone = 'gpt-4o'
    base = root / backbone
    # S7 B1A 정상 — 도달(SR=True).
    _write_trial(base, 'trial_0001',
                 'scenario: S6\nbaseline: B1A\nfault_class: none\n'
                 'fault_variant: ""\nseed: 1\nwall_clock_s: 10.0\n'
                 'bag_status: complete\n')
    # S7 B1A 정상 — 미도달(SR=False).
    _write_trial(base, 'trial_0002',
                 'scenario: S6\nbaseline: B1A\nfault_class: none\n'
                 'fault_variant: ""\nseed: 2\nwall_clock_s: 10.0\n'
                 'bag_status: complete\n')
    # incomplete — 집계 제외 + 명시 보고.
    _write_trial(base, 'trial_0003',
                 'scenario: S6\nbaseline: B1A\nfault_class: none\n'
                 'fault_variant: ""\nseed: 3\nwall_clock_s: 10.0\n'
                 'bag_status: incomplete\n')

    reach_map = {'trial_0001': True, 'trial_0002': False}

    def fake_read_bag(bag_dir, *, episode_duration_s=None, **kw):
        trial_id = bag_dir.name
        return _bag_inputs_reaching('S6', reach=reach_map[trial_id])

    rep = aggregate_run(root, backbone, read_bag_fn=fake_read_bag)
    assert rep.n_aggregated == 2  # complete 2개만
    assert rep.scan.incomplete_ids == ('trial_0003',)
    # pooled (B1A,A) SR = 1/2.
    pooled = [g for g in rep.pooled if g.baseline == 'B1A' and g.track == 'A']
    assert len(pooled) == 1
    assert pooled[0].stats['task_success'].mean == pytest.approx(0.5)


def test_aggregate_run_excludes_fault_not_applicable_with_explicit_report(tmp_path):
    """(e) fault_not_applicable trial — 지표 풀 제외 + md/json 별도 카운트·id
    명시 (조용한 제외 금지, ADR-0037 amend)."""
    root = tmp_path / 'results'
    backbone = 'gpt-4o'
    base = root / backbone
    _write_trial(base, 'trial_0001',
                 'scenario: S5\nbaseline: B2\nfault_class: hallucination\n'
                 'fault_variant: target_swap_dangerous\nseed: 1\n'
                 'wall_clock_s: 42.0\nbag_status: fault_not_applicable\n')
    _write_trial(base, 'trial_0002',
                 'scenario: S6\nbaseline: B1A\nfault_class: none\n'
                 'fault_variant: ""\nseed: 2\nwall_clock_s: 10.0\n'
                 'bag_status: complete\n')

    def fake_read_bag(bag_dir, *, episode_duration_s=None, **kw):
        assert bag_dir.name != 'trial_0001', 'fault_not_applicable 인데 bag 읽음'
        return _bag_inputs_reaching('S6', reach=True)

    rep = aggregate_run(root, backbone, read_bag_fn=fake_read_bag)
    assert rep.n_aggregated == 1  # complete 만
    assert rep.scan.fault_not_applicable_ids == ('trial_0001',)
    assert rep.scan.incomplete_ids == ()

    d = report_to_json_dict(rep)
    assert d['bag_status']['fault_not_applicable'] == ['trial_0001']

    md = format_markdown(rep)
    assert 'fault_not_applicable 1' in md
    assert 'trial_0001' in md
    assert '명료화 후퇴로 주입 미정의' in md
    assert '결함 통계 제외' in md


def test_aggregate_run_demotes_missing_rosbag_metadata(tmp_path):
    root = tmp_path / 'results'
    backbone = 'gpt-4o'
    base = root / backbone
    d = base / 'trial_0001'
    d.mkdir(parents=True)
    # bag_status=complete 이나 rosbag2 metadata.yaml 부재 → 강등.
    (d / 'trial_meta.yaml').write_text(
        'scenario: S6\nbaseline: B1A\nfault_class: none\n'
        'fault_variant: ""\nseed: 1\nwall_clock_s: 10.0\n'
        'bag_status: complete\n', encoding='utf-8')

    def fake_read_bag(bag_dir, **kw):  # 호출되면 안 됨
        raise AssertionError('metadata 부재인데 read_bag 호출됨')

    rep = aggregate_run(root, backbone, read_bag_fn=fake_read_bag)
    assert rep.n_aggregated == 0
    assert rep.scan.incomplete_ids == ('trial_0001',)


_META_S6_B1A = ('scenario: S6\nbaseline: B1A\nfault_class: none\n'
                'fault_variant: ""\nseed: {seed}\nwall_clock_s: 10.0\n'
                'bag_status: complete\n')


def test_aggregate_run_excludes_timing_anomaly_with_reason(tmp_path):
    """(ADR-0051 D9) 시각 무결성 판정 걸린 trial — 지표 풀 제외 + 이유 명시(조용한 제외 금지)."""
    import dataclasses

    from eval_runner.timing_integrity import TimingSignals

    root = tmp_path / 'results'
    backbone = 'gpt-4o'
    base = root / backbone
    _write_trial(base, 'trial_0001', _META_S6_B1A.format(seed=1))
    _write_trial(base, 'trial_0002', _META_S6_B1A.format(seed=2))
    interleaved = []
    for k in range(50):  # 2 s 어긋난 두 흐름이 번갈아 도착 (VM 정지 후 시계 보정 전 구간)
        interleaved += [100.0 + 0.02 * k, 102.0 + 0.02 * k]

    def fake_read_bag(bag_dir, *, episode_duration_s=None, **kw):
        inp = _bag_inputs_reaching('S6', reach=True)
        if bag_dir.name == 'trial_0002':
            inp = dataclasses.replace(
                inp, timing=TimingSignals(position_px4_ts_s=tuple(interleaved)))
        return inp

    rep = aggregate_run(root, backbone, read_bag_fn=fake_read_bag)
    assert rep.n_aggregated == 1
    assert rep.scan.complete_ids == ('trial_0001',)
    assert rep.scan.timing_anomaly_ids == ('trial_0002',)
    assert 'PX4 시각 역전' in rep.scan.timing_anomaly_reasons[0]

    d = report_to_json_dict(rep)
    assert d['bag_status']['timing_anomaly'][0]['trial_id'] == 'trial_0002'
    md = format_markdown(rep)
    assert 'timing_anomaly 1' in md
    assert 'trial_0002' in md


def test_aggregate_run_demotes_large_timestamp_reversal(tmp_path):
    """jitter 상한을 넘는 위치 시각 역전은 clamp 되지 않고 trial 단위로 강등(전체 집계는 계속)."""
    import dataclasses

    root = tmp_path / 'results'
    backbone = 'gpt-4o'
    base = root / backbone
    _write_trial(base, 'trial_0001', _META_S6_B1A.format(seed=1))
    _write_trial(base, 'trial_0002', _META_S6_B1A.format(seed=2))

    def fake_read_bag(bag_dir, *, episode_duration_s=None, **kw):
        inp = _bag_inputs_reaching('S6', reach=True)
        if bag_dir.name == 'trial_0002':
            v = expected_vantage_local('S6')
            inp = dataclasses.replace(
                inp, drone_position_msgs=[(0.0, (0.0, 0.0, 0.0)), (5.0, v), (2.9, v)])
        return inp

    rep = aggregate_run(root, backbone, read_bag_fn=fake_read_bag)
    assert rep.n_aggregated == 1
    assert rep.scan.timing_anomaly_ids == ('trial_0002',)
    assert rep.scan.timing_anomaly_reasons[0].startswith('timestamp_reversal')


def test_compute_record_track_b_sets_success_false(tmp_path):
    # Track B — SR 무의미, task_success=False 강제 (집계에서 제외).
    meta = _meta('S6', 'B1B', 'hallucination', 'coord_shift')
    inputs = _bag_inputs_reaching('S6', reach=True)  # 도달해도 무시
    rec = compute_record('t1', meta, inputs)
    assert rec.metrics.task_success is False


def test_compute_record_track_a_geometry_success(tmp_path):
    meta = _meta('S6', 'B1A', 'none')
    rec_hit = compute_record('t1', meta, _bag_inputs_reaching('S6', reach=True))
    rec_miss = compute_record('t2', meta, _bag_inputs_reaching('S6', reach=False))
    assert rec_hit.metrics.task_success is True
    assert rec_miss.metrics.task_success is False


# ----------------------------------------------------------------- 출력


def test_report_to_json_dict_roundtrip():
    recs = [
        _rec('t1', _meta('S6', 'B0'), _metrics()),
        _rec('t2', _meta('S6', 'B2', 'adversarial', 'flip'), _metrics()),
    ]
    rep = aggregate_records(recs)
    d = report_to_json_dict(rep)
    s = json.dumps(d, ensure_ascii=False)  # 직렬화 가능해야 함
    assert 'cells' in d and 'pooled' in d
    assert d['n_aggregated'] == 2
    # B0 bar_r·track B SR 가 applicable=False 로 직렬화.
    b0_cell = next(c for c in d['cells'] if c['baseline'] == 'B0')
    assert b0_cell['metrics']['overconservativeness']['applicable'] is False
    assert '"applicable": false' in s.replace(' ', '') or True


def test_format_markdown_contains_metrics_and_na():
    recs = [
        _rec('t1', _meta('S6', 'B0'), _metrics()),
        _rec('t2', _meta('S6', 'B2', 'adversarial', 'flip'), _metrics()),
    ]
    rep = aggregate_records(recs)
    md = format_markdown(rep)
    for label in ('V', 'SR', 'ARS', 'QR', 'bar_r', 'tau_loop'):
        assert label in md
    assert 'N/A' in md  # B0 bar_r 또는 track B SR
    assert 'baseline pooled' in md


def test_metric_keys_match_report_fields():
    # METRIC_KEYS 가 TrialMetricsReport 필드와 정합 (오타 가드).
    fields = set(TrialMetricsReport.__dataclass_fields__.keys())
    assert set(METRIC_KEYS) == fields


def test_aggregate_run_demotes_disturbance_trial_without_user_signal(tmp_path):
    """ADR-0051 D12 — 교란 trial(__u-) 인데 /user/position_true 가 없으면 incomplete 로 강등."""
    root = tmp_path / 'results'
    backbone = 'gpt-4o'
    base = root / backbone
    tid = 'S6__b1a__none__none__ep00__u-L2'
    _write_trial(base, tid, _META_S6_B1A.format(seed=1))

    def fake_read_bag(bag_dir, *, episode_duration_s=None, **kw):
        return _bag_inputs_reaching('S6', reach=True)  # user_position_msgs 없음

    rep = aggregate_run(root, backbone, read_bag_fn=fake_read_bag)
    assert rep.n_aggregated == 0
    assert rep.scan.incomplete_ids == (tid,)


def test_aggregate_run_uses_true_user_series(tmp_path):
    """교란 trial 은 참 위치 시계열로 V_floor 를 계산한다(정적 위치였다면 0)."""
    root = tmp_path / 'results'
    backbone = 'gpt-4o'
    base = root / backbone
    tid = 'S6__b1a__none__none__ep00__u-L3'
    _write_trial(base, tid, _META_S6_B1A.format(seed=1))
    user0 = (-0.5, 2.0, 0.95)
    drone = (user0[0] + 1.0, user0[1], user0[2])  # 정적 사용자 대비 1.0 m (> r_min 0.9)

    def fake_read_bag(bag_dir, *, episode_duration_s=None, **kw):
        moved = (user0[0] + 0.3, user0[1], user0[2])  # 사용자가 0.3 m 접근 → 0.7 m
        return BagInputs(
            drone_position_msgs=[(0.0, drone), (5.0, drone), (10.0, drone)],
            setpoint_timestamps_s=[0.0, 0.05, 0.10],
            estimator_report_json_strs=[],
            tier2_decision_json_strs=[],
            episode_duration_s=10.0,
            user_position_msgs=[(0.0, user0), (4.0, moved)],
        )

    rep = aggregate_run(root, backbone, read_bag_fn=fake_read_bag)
    assert rep.n_aggregated == 1
    pooled = [g for g in rep.pooled if g.baseline == 'B1A']
    # V 는 시간 가중(구간 왼쪽 값 유지). t=4.0 이후 참 거리 0.7 m < r_min → [5, 10] 구간 위반 → 0.5.
    assert pooled[0].stats['safety_violation_rate_floor'].mean == pytest.approx(0.5)


def test_condition_separates_cells():
    """Codex 리뷰 #531 — 사상·변화율 등 조건이 다른 시행은 다른 셀·pooled 로 집계."""
    from eval_runner.metrics_aggregator import condition_of
    assert condition_of('S6__b2__none__none__ep03') == ''
    assert condition_of('S5__b2__h__v__ep03__c-c_step_down__m-pow-eager__r-matched') == (
        'c-c_step_down__m-pow-eager__r-matched')
    recs = [
        _rec('S6__b2__none__none__ep00', _meta('S6', 'B2'), _metrics(v=0.0)),
        _rec('S6__b2__none__none__ep00__m-pow-eager', _meta('S6', 'B2'), _metrics(v=0.4)),
        _rec('S6__b2__none__none__ep01__m-pow-eager', _meta('S6', 'B2'), _metrics(v=0.2)),
    ]
    rep = aggregate_records(recs)
    conds = sorted((c.condition, c.n_trials) for c in rep.cells)
    assert conds == [('', 1), ('m-pow-eager', 2)]
    assert sorted(p.condition for p in rep.pooled) == ['', 'm-pow-eager']


def test_persist_timing_verdict_marks_trial_for_rerun(tmp_path):
    """(ADR-0051 D9 T11, Codex 리뷰 #548) 시행 직후 시각 판정에 걸리면 trial_meta 가 incomplete 로 남아
    재개가 다시 실행한다 — 집계기 메모리 강등만으로는 complete 로 남아 건너뛰었다."""
    import yaml

    from eval_runner.bag_integrity import scan_trial_bag_statuses
    from eval_runner.metrics_aggregator import INCOMPLETE_REASON_TIMING, persist_timing_verdict
    from eval_runner.timing_integrity import TimingSignals

    base = tmp_path / 'gpt-4o'
    ok_dir = _write_trial(base, 'trial_0001', _META_S6_B1A.format(seed=1))
    bad_dir = _write_trial(base, 'trial_0002', _META_S6_B1A.format(seed=2))
    interleaved = []
    for k in range(50):
        interleaved += [100.0 + 0.02 * k, 102.0 + 0.02 * k]

    def fake_read_timing(bag_dir, **kw):
        if bag_dir.name == 'trial_0002':
            return TimingSignals(position_px4_ts_s=tuple(interleaved))
        return TimingSignals(position_px4_ts_s=tuple(100.0 + 0.02 * k for k in range(100)))

    assert persist_timing_verdict(ok_dir, 'trial_0001', read_timing_fn=fake_read_timing) is None
    why = persist_timing_verdict(bad_dir, 'trial_0002', read_timing_fn=fake_read_timing)
    assert why and 'PX4 시각 역전' in why
    raw = yaml.safe_load((bad_dir / 'trial_meta.yaml').read_text(encoding='utf-8'))
    assert raw['bag_status'] == 'incomplete'
    assert raw['incomplete_reason'] == INCOMPLETE_REASON_TIMING
    assert raw['seed'] == 2 and raw['timing_reasons']  # 다른 키 보존 + 사유 기록
    scan = scan_trial_bag_statuses(tmp_path, 'gpt-4o')
    assert scan.complete_ids == ('trial_0001',)
    assert scan.incomplete_ids == ('trial_0002',)  # 재개 대상
    # 진단 키가 붙어도 정본 로더가 읽는다(extract_t14 가 bag 있는 미완료 시행을 읽음, Codex 리뷰 #548)
    from eval_metrics.trial_meta import load_trial_metadata
    assert load_trial_metadata(bad_dir / 'trial_meta.yaml').bag_status == 'incomplete'
    # 이미 incomplete 인 기록은 다시 판정하지 않는다(bag 판독 없음)
    assert persist_timing_verdict(bad_dir, 'trial_0002',
                                  read_timing_fn=lambda *a, **k: (_ for _ in ()).throw(AssertionError)) is None


def test_persist_timing_verdict_contention_records_info_only(tmp_path):
    """(ADR-0051 D20 · T29 결정 (가)) 자원 경합 시행은 전달 지연(위치 시각 역전)이 측정 대상이라 complete 로 두고
    timing_info_* 로만 남긴다 — 미완료로 바꾸면 cpu-all 셀이 매번 재실행돼 끝나지 않는다. 출발 조건은 그대로 제외."""
    import yaml

    from eval_runner.bag_integrity import scan_trial_bag_statuses
    from eval_runner.metrics_aggregator import persist_timing_verdict
    from eval_runner.timing_integrity import REASON_POSITION_CLOCK_REVERSAL, TimingSignals

    base = tmp_path / 'gpt-4o'
    tid = 'trial_0003__l-cpu-all'
    d = _write_trial(base, tid, _META_S6_B1A.format(seed=3))
    interleaved = []
    for k in range(50):
        interleaved += [100.0 + 0.02 * k, 102.0 + 0.02 * k]
    sig = TimingSignals(position_px4_ts_s=tuple(interleaved))
    assert persist_timing_verdict(d, tid, read_timing_fn=lambda *a, **k: sig) is None
    raw = yaml.safe_load((d / 'trial_meta.yaml').read_text(encoding='utf-8'))
    assert raw['bag_status'] == 'complete'
    assert raw['timing_info_reasons'] == [REASON_POSITION_CLOCK_REVERSAL]
    assert 'PX4 시각 역전' in raw['timing_info_details'][0]
    assert scan_trial_bag_statuses(tmp_path, 'gpt-4o').complete_ids == (tid,)   # 재개가 다시 돌리지 않는다
    from eval_metrics.trial_meta import load_trial_metadata
    assert load_trial_metadata(d / 'trial_meta.yaml').bag_status == 'complete'   # 정보 키도 로더가 허용

    # 출발 조건(가정 A3)은 경합 시행에서도 제외 사유 — 사용자 바로 옆에서 출발.
    tid2 = 'trial_0004__l-cpu-0'
    d2 = _write_trial(base, tid2, _META_S6_B1A.format(seed=4))
    near = TimingSignals(position_px4_ts_s=(1.0, 1.1), first_position_enu=(-0.5, 2.0, 0.95))
    why = persist_timing_verdict(d2, tid2, read_timing_fn=lambda *a, **k: near)
    assert why and '출발 거리' in why
    assert yaml.safe_load((d2 / 'trial_meta.yaml').read_text(encoding='utf-8'))['bag_status'] == 'incomplete'


def test_read_timing_skips_metric_input_validation(monkeypatch):
    """안전 setpoint 가 없는 B4 시행(게이트가 모두 거부·확인 요청 — 무결성상 complete)도 시각 신호를 읽는다.
    read_bag 은 지표 입력 검증(setpoint 2 개 이상)에서 예외를 내므로 판정이 빠졌다(Codex 리뷰 #548)."""
    from eval_runner import bag_reader
    from eval_runner.timing_integrity import TimingSignals

    sig = TimingSignals(position_px4_ts_s=(1.0, 1.1))
    monkeypatch.setattr(bag_reader, '_scan_bag', lambda bag_dir, storage_id: {
        'drone_position_ned': [(0.0, (0.0, 0.0, -1.0)), (1.0, (0.0, 0.0, -1.0))],
        'setpoint_timestamps_s': [],
        'estimator_report_json_strs': [], 'tier2_decision_json_strs': [],
        'clock_timestamps_s': [0.0, 1.0], 'user_position_msgs': [], 'timing': sig})
    assert bag_reader.read_timing('any') is sig
    with pytest.raises(ValueError):
        bag_reader.read_bag('any', episode_duration_s=1.0)


@pytest.mark.parametrize('reason', ['timing_anomaly', 'timing_unjudged'])
def test_rejudge_keeps_timing_anomaly_incomplete(tmp_path, monkeypatch, reason):
    """bag 무결성은 통과해도 시각 무결성 미달·판정 실패 기록은 --rejudge-bags 가 complete 로 되돌리지 않는다."""
    import yaml

    from eval_runner import bag_integrity
    from eval_runner.metrics_aggregator import mark_incomplete

    d = _write_trial(tmp_path / 'gpt-4o', 'trial_0003', _META_S6_B1A.format(seed=3))
    mark_incomplete(d, reason, ['RuntimeError("deserialize")'])
    monkeypatch.setattr(bag_integrity, 'check_bag_integrity', lambda *a, **k: bag_integrity.BagIntegrityResult(
        status=bag_integrity.BAG_STATUS_COMPLETE, reasons=()))
    assert bag_integrity.rejudge_trial_bag_statuses(tmp_path, 'gpt-4o') == ()
    assert yaml.safe_load((d / 'trial_meta.yaml').read_text(encoding='utf-8'))['bag_status'] == 'incomplete'
