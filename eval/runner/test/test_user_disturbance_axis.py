"""사용자 교란 수준 축 — TrialSpec·격자 확장·run_one·launch 구성 (ADR-0051 D12)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from eval_faults.fault_scenario import load_fault_scenario
from eval_runner.grid import default_fault_scenario_paths
from eval_runner.launch_composition import (
    ENFORCED_RADIUS_TOPIC,
    RADIUS_RATE_TOPIC,
    NODE_NAME_TIER1,
    NODE_NAME_USER_MOTION,
    USER_POSITION_MEASURED_TOPIC,
    USER_POSITION_TRUE_TOPIC,
    compose_trial_node_specs,
)
from eval_runner.run_one import build_trial_from_coords
from eval_runner.runner import RunConfig, plan_run, plan_to_json_obj, select_trials


def _fault_name() -> str:
    return load_fault_scenario(default_fault_scenario_paths()[0]).name


def _trial(baseline='b1a', level='none'):
    return build_trial_from_coords('S5', baseline, _fault_name(), 3, user_disturbance=level)


def _specs_by_name(trial):
    return {s.name: s for s in compose_trial_node_specs(trial)}


def _record_topics(trial):
    return next(s for s in compose_trial_node_specs(trial) if s.kind == 'process'
                ).parameters['topics']


def test_default_is_none_and_trial_id_unchanged():
    t = _trial()
    assert t.user_disturbance == 'none'
    assert '__u-' not in t.trial_id


def test_invalid_level_rejected():
    with pytest.raises(ValueError):
        replace(_trial(), user_disturbance='L9')


def test_trial_id_suffix_and_shared_seed():
    base, l2 = _trial(), _trial(level='L2')
    assert l2.trial_id == base.trial_id + '__u-L2'
    assert l2.seed == base.seed  # 짝지은 비교 — 수준 간 seed 공유


def test_grid_expansion_by_level():
    cfg = RunConfig(scenarios=['S5'], baselines=['b1a', 'b2'], faults=[_fault_name()],
                    n_episodes=2, output_root=Path('results/trials'),
                    user_disturbances=('L1', 'L2', 'L3'))
    trials = select_trials(cfg)
    assert len(trials) == 2 * 2 * 3
    assert {t.user_disturbance for t in trials} == {'L1', 'L2', 'L3'}
    assert len({t.trial_id for t in trials}) == len(trials)
    plan = plan_to_json_obj(plan_run(cfg))
    assert {it['user_disturbance'] for it in plan['trials']} == {'L1', 'L2', 'L3'}


def test_launch_without_disturbance_unchanged():
    specs = _specs_by_name(_trial())
    assert NODE_NAME_USER_MOTION not in specs
    assert 'user_position_topic' not in specs[NODE_NAME_TIER1].parameters
    topics = _record_topics(_trial())
    assert USER_POSITION_TRUE_TOPIC not in topics
    assert ENFORCED_RADIUS_TOPIC in topics  # 필터 장착 baseline 은 항상 기록


def test_launch_with_disturbance():
    t = _trial(level='L3')
    specs = _specs_by_name(t)
    assert specs[NODE_NAME_TIER1].parameters['user_position_topic'] == USER_POSITION_MEASURED_TOPIC
    um = specs[NODE_NAME_USER_MOTION].parameters
    assert um['level'] == 'L3' and um['seed'] == t.seed
    assert (um['user_local_x'], um['user_local_y'], um['user_local_z']) == (-0.5, 2.0, 0.95)
    topics = _record_topics(t)
    assert USER_POSITION_TRUE_TOPIC in topics and USER_POSITION_MEASURED_TOPIC in topics


def test_b0_does_not_record_enforced_radius():
    assert ENFORCED_RADIUS_TOPIC not in _record_topics(_trial(baseline='b0'))


def test_radius_rate_topic_b2_only():
    # ADR-0051 D76 — B2 만 반경 변화율 진단 토픽을 내고 기록한다. 다른 기준선의 그래프는 불변.
    b2 = _specs_by_name(_trial(baseline='b2'))[NODE_NAME_TIER1].parameters
    assert b2['radius_rate_topic'] == RADIUS_RATE_TOPIC
    assert RADIUS_RATE_TOPIC in _record_topics(_trial(baseline='b2'))
    for b in ('b0', 'b1a'):
        assert 'radius_rate_topic' not in _specs_by_name(_trial(baseline=b))[NODE_NAME_TIER1].parameters
        assert RADIUS_RATE_TOPIC not in _record_topics(_trial(baseline=b))


def test_approach_levels_zero_noise_axis():
    # ADR-0051 D35 — A05·A10 은 schemas·발생기 속도 표가 같은 수준 집합을 쓴다.
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'sim' / 'sim_user_marker'))
    from sim_user_marker.user_motion import LEVEL_NOISE_HALF_WIDTH_M, LEVEL_SPEED_MPS
    from eval_runner.schemas import USER_DISTURBANCE_LEVELS
    assert set(USER_DISTURBANCE_LEVELS) - {'none'} == set(LEVEL_SPEED_MPS) == set(LEVEL_NOISE_HALF_WIDTH_M)
    t = _trial(baseline='b2', level='A10')
    assert t.trial_id == _trial(baseline='b2').trial_id + '__u-A10'
    um = _specs_by_name(t)[NODE_NAME_USER_MOTION].parameters
    assert um['level'] == 'A10'
    assert 'noise_half_width_m' not in um  # 노드가 수준별 기본값(0)을 쓴다
    cfg = RunConfig(scenarios=['S5', 'S6'], baselines=['b1a'], faults=[_fault_name()],
                    n_episodes=10, output_root=Path('results/trials'), user_disturbances=('A05', 'A10'))
    assert len(select_trials(cfg)) == 2 * 1 * 10 * 2
