"""CBF 파라미터 민감도 축 (ADR-0051 D19, 심사자 R2-13)."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest

from eval_runner.launch_composition import NODE_NAME_TIER1, compose_trial_node_specs
from eval_runner.metrics_aggregator import (
    _resolve_trial_params,
    condition_of,
    radius_map_of,
    sensitivity_of,
)
from eval_runner.run_one import build_trial_from_coords
from eval_runner.runner import RunConfig, plan_run, plan_to_json_obj, select_trials
from eval_runner.schemas import SENSITIVITY_IDS

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / 'sim' / 'scenario_params'))
from scenario_params.params import SENSITIVITY_CONFIGS, tier1_cbf_params  # noqa: E402


def _trial(sens='nominal', baseline='b2', conf='live'):
    t = build_trial_from_coords('S6', baseline, 'none_baseline', 0, sensitivity=sens)
    return replace(t, confidence_source=conf)


def test_ids_match_single_source():
    assert SENSITIVITY_IDS == tuple(SENSITIVITY_CONFIGS)


def test_suffix_last_and_parsers():
    assert '__p-' not in _trial().trial_id                     # 명목값은 기존 trial_id 불변
    t = replace(_trial('rmin0.6'), radius_map='pow-hold', user_disturbance='L1')
    assert t.trial_id.endswith('__m-pow-hold__u-L1__p-rmin0.6')
    assert sensitivity_of(t.trial_id) == 'rmin0.6'
    assert radius_map_of(t.trial_id) == 'pow-hold'
    assert condition_of(t.trial_id) == 'm-pow-hold__u-L1__p-rmin0.6'
    assert sensitivity_of(_trial().trial_id) == 'nominal'


def test_invalid_rejected():
    with pytest.raises(ValueError):
        replace(_trial(), sensitivity='rmin9')


@pytest.mark.parametrize('sens', SENSITIVITY_IDS)
def test_launch_passes_to_tier1_and_estimator(sens):
    specs = {s.name: s for s in compose_trial_node_specs(_trial(sens))}
    tier1 = specs[NODE_NAME_TIER1].parameters
    if sens == 'nominal':
        assert 'sensitivity' not in tier1                      # 기존 launch 구성 불변
    else:
        assert tier1['sensitivity'] == sens
    est = next(s for s in specs.values() if s.package == 'intent_confidence'
               and 'dot_c_max' in s.parameters)
    assert est.parameters['dot_c_max'] == pytest.approx(tier1_cbf_params('S6', sens)['dot_c_max'])


def test_metrics_use_trial_config():
    """지표의 r_min·r_max 가 trial 구성과 같다(tier1 이 집행한 값 기준)."""
    class _Meta:
        scenario = 'S6'
        baseline = 'B2'
    for sens in SENSITIVITY_IDS:
        _, _, r_min, r_max = _resolve_trial_params(_Meta, _trial(sens).trial_id)
        p = tier1_cbf_params('S6', sens)
        assert (r_min, r_max) == (p['r_min'], p['r_max'])
    _, _, r_min, _ = _resolve_trial_params(_Meta)              # trial_id 생략 = 명목값
    assert r_min == tier1_cbf_params('S6')['r_min']


def test_grid_expansion():
    cfg = RunConfig(scenarios=['S6'], baselines=['b2'], faults=['none_baseline'], n_episodes=2,
                    output_root=Path('x'), sensitivities=SENSITIVITY_IDS)
    trials = select_trials(cfg)
    n = 2 * len(SENSITIVITY_IDS)
    assert len(trials) == n and len({t.trial_id for t in trials}) == n
    assert {it['sensitivity'] for it in plan_to_json_obj(plan_run(cfg))['trials']} == set(SENSITIVITY_IDS)
    # seed 는 구성과 무관(같은 에피소드의 구성들이 같은 실현을 공유 — 짝지은 비교)
    by_ep = {}
    for t in trials:
        by_ep.setdefault(t.episode_id, set()).add(t.seed)
    assert all(len(s) == 1 for s in by_ep.values())
