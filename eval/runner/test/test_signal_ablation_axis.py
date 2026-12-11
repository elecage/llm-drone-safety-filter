"""신뢰도 추정기 ablation 축 (ADR-0051 D42 셀 E)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from eval_runner.launch_composition import NODE_NAME_ESTIMATOR, compose_trial_node_specs
from eval_runner.metrics_aggregator import contention_of, radius_map_of, sensitivity_of, signal_ablation_of
from eval_runner.run_one import build_trial_from_coords
from eval_runner.runner import RunConfig, plan_run, plan_to_json_obj, select_trials
from eval_runner.schemas import SIGNAL_ABLATION_IDS


def _trial(abl='none', **kw):
    return build_trial_from_coords('S6', 'b4', 'none_baseline', 0, signal_ablation=abl, **kw)


def test_ids():
    assert SIGNAL_ABLATION_IDS == ('none', 'entropy_only')


def test_suffix_and_parsers():
    assert '__a-' not in _trial().trial_id
    t = _trial('entropy_only')
    assert t.trial_id.endswith('__ep00__a-entropy_only')
    assert signal_ablation_of(t.trial_id) == 'entropy_only'
    assert signal_ablation_of(_trial().trial_id) == 'none'
    t2 = replace(t, sensitivity='gamma2', contention='cpu-all', radius_map='pow-hold')
    assert t2.trial_id.endswith('__p-gamma2__l-cpu-all__a-entropy_only')
    assert sensitivity_of(t2.trial_id) == 'gamma2'
    assert contention_of(t2.trial_id) == 'cpu-all'
    assert radius_map_of(t2.trial_id) == 'pow-hold'


def test_seed_unchanged():
    assert _trial('entropy_only').seed == _trial().seed


def test_only_live():
    with pytest.raises(ValueError):
        _trial('entropy_only', confidence_source='synthetic:c_constant_1')
    with pytest.raises(ValueError):
        _trial('shuffled')


def test_launch_param():
    def est(t):
        return next(s for s in compose_trial_node_specs(t) if s.name == NODE_NAME_ESTIMATOR).parameters
    assert est(_trial('entropy_only'))['signal_ablation'] == 'entropy_only'
    assert est(_trial('entropy_only'))['estimator_mode'] == 'live'
    assert 'signal_ablation' not in est(_trial())


def test_grid_expansion_and_plan():
    cfg = RunConfig(scenarios=['S6'], baselines=['b4'], faults=['none_baseline'], n_episodes=1,
                    output_root=Path('x'), signal_ablations=('none', 'entropy_only'))
    trials = select_trials(cfg)
    assert [t.signal_ablation for t in trials] == ['none', 'entropy_only']
    obj = plan_to_json_obj(plan_run(cfg))
    assert [t['signal_ablation'] for t in obj['trials']] == ['none', 'entropy_only']


@pytest.mark.parametrize('fault', ['none_baseline', 'hallucination_target_swap_dangerous',
                                   'hallucination_direction_toward_user'])
def test_cell_e_compositions(fault):
    """셀 E 세 방식이 통합 스택 B4 에서 합성된다 — 무작위 대응은 합성 프로파일(external), 나머지는 live."""
    def est(t):
        return next(s for s in compose_trial_node_specs(t, 'gpt-4o') if s.name == NODE_NAME_ESTIMATOR).parameters
    shuf = build_trial_from_coords('S5', 'b4', fault, 0, confidence_source='synthetic:shuf_03')
    assert est(shuf)['estimator_mode'] == 'external' and shuf.trial_id.endswith('__c-shuf_03')
    ent = build_trial_from_coords('S5', 'b4', fault, 0, signal_ablation='entropy_only')
    assert est(ent)['estimator_mode'] == 'live' and est(ent)['signal_ablation'] == 'entropy_only'
    full = build_trial_from_coords('S5', 'b4', fault, 0)
    assert est(full)['estimator_mode'] == 'live' and 'signal_ablation' not in est(full)


@pytest.mark.parametrize('baseline', ['b2', 'b4'])
def test_cell_c_forced_confidence_composition(baseline):
    """셀 C 수정안 — 통합 스택에서 합성 신뢰도 c = 1 과 방향 혼동 결함을 함께 합성한다."""
    t = build_trial_from_coords('S6', baseline, 'hallucination_direction_toward_user', 0,
                                confidence_source='synthetic:c_constant_1')
    est = next(s for s in compose_trial_node_specs(t, 'gpt-4o') if s.name == NODE_NAME_ESTIMATOR).parameters
    assert est['estimator_mode'] == 'external'
    assert t.trial_id.endswith('__ep00__c-c_constant_1')


@pytest.mark.parametrize('baseline', ['b2', 'b4'])
def test_user_object_fault_composition(baseline, monkeypatch):
    """D40 보완 2 ③ — 휠체어 등록(SCENE_EXTRA_OBJECTS) 셸에서 사용자 옆 물체 결함이 합성되고 장면 문맥에 휠체어가 들어간다."""
    import json
    monkeypatch.setenv('SCENE_EXTRA_OBJECTS', 'wheelchair')
    t = build_trial_from_coords('S6', baseline, 'hallucination_user_object_inspect_then_move', 0)
    specs = compose_trial_node_specs(t, 'gpt-4o')
    inj = next(s for s in specs if 'scene_objects_json' in s.parameters)
    assert 'wheelchair' in [o['name'] for o in json.loads(inj.parameters['scene_objects_json'])]
