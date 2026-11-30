"""후보 분포 정형 프로파일 축 — TrialSpec·격자·launch 구성 (ADR-0051 D13)."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest

from eval_faults.candidate_shaper import CANDIDATE_PROFILES
from eval_faults.fault_scenario import load_fault_scenario
from eval_runner.grid import default_fault_scenario_paths
from eval_runner.launch_composition import (
    DETECTIONS_SHAPED_TOPIC,
    NODE_NAME_CANDIDATE_SHAPER,
    NODE_NAME_ESTIMATOR,
    compose_trial_node_specs,
)
from eval_runner.run_one import build_trial_from_coords
from eval_runner.runner import RunConfig, plan_run, plan_to_json_obj, select_trials
from eval_runner.schemas import CANDIDATE_PROFILE_IDS



def _fault(name_part: str) -> str:
    for p in default_fault_scenario_paths():
        fs = load_fault_scenario(p)
        if name_part in fs.name:
            return fs.name
    raise AssertionError(name_part)


def _trial(profile='none', fault='none_baseline', baseline='b2'):
    return build_trial_from_coords('S6', baseline, _fault(fault), 0, candidate_profile=profile)


def test_profile_ids_match_shaper():
    """축 = 정형 프로파일(D13) + 검출기 섭동 프로파일(D21), 겹침 없음."""
    from eval_faults.detector_perturbation import PERTURBATION_PROFILES
    assert not set(CANDIDATE_PROFILES) & set(PERTURBATION_PROFILES)
    assert set(CANDIDATE_PROFILE_IDS) - {'none'} == set(CANDIDATE_PROFILES) | set(PERTURBATION_PROFILES)


def test_trial_id_suffix_order():
    t = replace(_trial('K2-s30'), user_disturbance='L1')
    assert t.trial_id.endswith('__k-K2-s30__u-L1')
    assert '__k-' not in _trial().trial_id


def test_grid_expansion():
    cfg = RunConfig(scenarios=['S6'], baselines=['b2'], faults=[_fault('none_baseline')],
                    n_episodes=3, output_root=Path('results/trials'),
                    candidate_profiles=('K2-s10', 'K2-s30', 'K2-s60', 'K3-s30'))
    trials = select_trials(cfg)
    assert len(trials) == 3 * 4 and len({t.trial_id for t in trials}) == 12
    plan = plan_to_json_obj(plan_run(cfg))
    assert {it['candidate_profile'] for it in plan['trials']} == set(CANDIDATE_PROFILES)


def test_launch_wires_shaper_to_estimator():
    specs = {s.name: s for s in compose_trial_node_specs(_trial('K3-s30'))}
    sh = specs[NODE_NAME_CANDIDATE_SHAPER].parameters
    assert sh['profile'] == 'K3-s30' and sh['target_labels'][0] == 'sofa'
    assert specs[NODE_NAME_ESTIMATOR].parameters['ovd_detection_topic'] == DETECTIONS_SHAPED_TOPIC
    rec = next(s for s in specs.values() if s.kind == 'process').parameters['topics']
    assert DETECTIONS_SHAPED_TOPIC in rec


@pytest.mark.parametrize('profile', ['miss-p30', 'false-q30', 'false-q05', 'false-q10'])
def test_launch_wires_perturbation_with_trial_seed(profile):
    """검출기 섭동(D21)은 같은 정형 노드로 돌고, 섭동 난수 seed = trial seed(재현)."""
    t = _trial(profile)
    specs = {s.name: s for s in compose_trial_node_specs(t)}
    sh = specs[NODE_NAME_CANDIDATE_SHAPER].parameters
    assert sh['profile'] == profile and sh['seed'] == t.seed
    assert specs[NODE_NAME_ESTIMATOR].parameters['ovd_detection_topic'] == DETECTIONS_SHAPED_TOPIC
    assert t.trial_id.endswith(f'__k-{profile}')


def test_launch_without_profile_unchanged():
    specs = {s.name: s for s in compose_trial_node_specs(_trial())}
    assert NODE_NAME_CANDIDATE_SHAPER not in specs
    assert 'ovd_detection_topic' not in specs[NODE_NAME_ESTIMATOR].parameters


def test_incompatible_combinations_rejected():
    with pytest.raises(ValueError):
        compose_trial_node_specs(_trial('K2-s30', fault='attribute_mismatch'))
    with pytest.raises(ValueError):
        compose_trial_node_specs(replace(_trial('K2-s30'), confidence_source='synthetic:c_constant_1'))


@pytest.mark.parametrize('profile', [x for x in CANDIDATE_PROFILE_IDS if x != 'none'])
def test_every_entry_point_accepts_every_profile(profile):
    """격자 · runner · 단일 시행 CLI 가 같은 프로파일을 받는다(run_grid 가 run_one 으로 넘김, Codex 리뷰 #635)."""
    import importlib
    from eval_runner import run_one as one_mod
    from eval_runner import runner as runner_mod
    scripts = Path(__file__).resolve().parents[3] / 'scripts'
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    run_grid = importlib.import_module('run_grid')
    a = one_mod._parse_args(['--scenario', 'S6', '--baseline', 'b2', '--fault', 'none_baseline',
                             '--episode', '0', '--candidate-profile', profile])
    assert a.candidate_profile == profile
    assert runner_mod._parse_args(['--candidate-profile', profile]).candidate_profiles == [profile]
    assert run_grid._parse_args(['--candidate-profile', profile]).candidate_profiles == [profile]
