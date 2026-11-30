"""r(c) 사상 축 — TrialSpec·격자·launch 구성·지표 사상 선택 (ADR-0051 D14)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from eval_faults.fault_scenario import load_fault_scenario
from eval_runner.grid import default_fault_scenario_paths
from eval_runner.launch_composition import (
    NODE_NAME_ESTIMATOR,
    NODE_NAME_TIER1,
    compose_trial_node_specs,
)
from eval_runner.metrics_aggregator import radius_map_of
from eval_runner.run_one import build_trial_from_coords
from eval_runner.runner import RunConfig, plan_run, plan_to_json_obj, select_trials
from eval_runner.schemas import RADIUS_MAP_IDS
from scenario_params.radius_maps import RADIUS_MAP_NAMES


def _none_fault() -> str:
    for p in default_fault_scenario_paths():
        fs = load_fault_scenario(p)
        if fs.name == 'none_baseline':
            return fs.name
    raise AssertionError


def _trial(m='affine', rate='shared'):
    return build_trial_from_coords('S6', 'b2', _none_fault(), 0, radius_map=m, map_rate=rate)


def _specs(t):
    return {s.name: s for s in compose_trial_node_specs(t)}


def test_ids_match_single_source():
    assert set(RADIUS_MAP_IDS) == set(RADIUS_MAP_NAMES)


def test_default_unchanged():
    t = _trial()
    assert '__m-' not in t.trial_id and '__r-' not in t.trial_id
    sp = _specs(t)
    assert 'radius_map' not in sp[NODE_NAME_TIER1].parameters
    assert radius_map_of(t.trial_id) == 'affine'


def test_shared_rate_disables_strict_availability():
    t = _trial('pow-eager')
    assert t.trial_id.endswith('__m-pow-eager')
    tp = _specs(t)[NODE_NAME_TIER1].parameters
    assert tp['radius_map'] == 'pow-eager' and tp['availability_strict'] is False
    assert 'dot_c_max_override' not in tp


def test_matched_rate_sets_both_rates():
    t = _trial('deadband', 'matched')
    assert t.trial_id.endswith('__m-deadband__r-matched')
    sp = _specs(t)
    dcm = 0.5 / (7 / 6 * 2.5 * 0.9)   # u_max / ((1 + β) L_r), ADR-0051 D25
    assert sp[NODE_NAME_TIER1].parameters['dot_c_max_override'] == pytest.approx(dcm)
    assert sp[NODE_NAME_ESTIMATOR].parameters['dot_c_max'] == pytest.approx(dcm)
    assert 'availability_strict' not in sp[NODE_NAME_TIER1].parameters


def test_radius_map_of_with_other_suffixes():
    t = replace(_trial('pow-hold', 'matched'), candidate_profile='K2-s30', user_disturbance='L2')
    assert radius_map_of(t.trial_id) == 'pow-hold'


def test_grid_expansion_and_plan():
    cfg = RunConfig(scenarios=['S6'], baselines=['b2'], faults=[_none_fault()], n_episodes=2,
                    output_root=Path('results/trials'), radius_maps=('affine', 'pow-eager'),
                    map_rate='matched')
    trials = select_trials(cfg)
    assert len(trials) == 4 and {t.map_rate for t in trials} == {'matched'}
    plan = plan_to_json_obj(plan_run(cfg))
    assert {it['radius_map'] for it in plan['trials']} == {'affine', 'pow-eager'}


def test_invalid_values():
    with pytest.raises(ValueError):
        replace(_trial(), radius_map='step')
    with pytest.raises(ValueError):
        replace(_trial(), map_rate='fast')
