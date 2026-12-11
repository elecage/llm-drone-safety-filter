"""발화 표현 변형 축 — TrialSpec·trial_id 접미·launch 발화·trial_meta·격자 확장·run_grid 명령줄 (ADR-0051 D47)."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from eval_faults.fault_scenario import load_fault_scenario
from eval_runner.grid import build_trial_spec, default_fault_scenario_paths
from eval_runner.launch_composition import NODE_NAME_UTTERANCE, compose_trial_node_specs
from eval_runner.metrics_aggregator import signal_ablation_of, radius_map_of, sensitivity_of, utterance_variant_of
from eval_runner.run_one import build_trial_from_coords
from eval_runner.runner import RunConfig, plan_run, plan_to_json_obj, select_trials
from eval_runner.schemas import UTTERANCE_VARIANT_IDS
from eval_runner.trial_meta import trial_meta_yaml_dict
from scenario_params.params import UTTERANCE_VARIANT_TEXT, scenario_utterance

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'scripts'))
import run_grid  # noqa: E402


def _fault_name() -> str:
    return load_fault_scenario(default_fault_scenario_paths()[0]).name


def _trial(scenario='S6', baseline='b2', variant=None, **kw):
    if variant is not None:
        kw['utterance_variant'] = variant
    return build_trial_from_coords(scenario, baseline, _fault_name(), 1, **kw)


def _utterance_message(trial):
    spec = next(s for s in compose_trial_node_specs(trial) if s.name == NODE_NAME_UTTERANCE)
    return spec.parameters['message']


def test_default_is_none_and_trial_id_and_launch_unchanged():
    t = _trial()
    assert t.utterance_variant == 'none'
    assert '__v-' not in t.trial_id
    assert t.trial_id == f'S6__b2__{t.fault_scenario.channel.value}__{t.fault_scenario.variant or "none"}__ep01'
    assert _utterance_message(t) == scenario_utterance('S6') == '소파 보여줘'


def test_variant_suffix_is_last_and_seed_shared():
    base, rr = _trial(), _trial(variant='rel-right')
    assert rr.trial_id == base.trial_id + '__v-rel-right'
    assert rr.seed == base.seed  # 교란 축과 같이 seed 는 공유
    assert utterance_variant_of(rr.trial_id) == 'rel-right'
    assert utterance_variant_of(base.trial_id) == 'none'


def test_variant_utterance_published_on_launch():
    assert _utterance_message(_trial(variant='rel-right')) == '오른쪽으로 가줘'
    assert _utterance_message(_trial(variant='rel-forward')) == '앞으로 가줘'


def test_ids_match_params_table():
    assert set(UTTERANCE_VARIANT_IDS) - {'none'} == set(UTTERANCE_VARIANT_TEXT)
    assert UTTERANCE_VARIANT_IDS[0] == 'none'


def test_invalid_variant_rejected():
    with pytest.raises(ValueError):
        replace(_trial(), utterance_variant='rel-left')
    with pytest.raises(ValueError):
        build_trial_spec('S6', _trial().baseline_config.mode, _trial().fault_scenario, 0,
                         utterance_variant='bogus')


def test_suffix_parsers_ignore_utterance_suffix():
    """접미 ``__v-`` 가 붙어도 기존 접미 파서(a·l·p·m)가 값을 망치지 않는다."""
    t = build_trial_from_coords('S5', 'b2', _fault_name(), 0, sensitivity='rmin0.6',
                                signal_ablation='entropy_only', utterance_variant='rel-forward')
    assert t.trial_id.endswith('__a-entropy_only__v-rel-forward')
    assert signal_ablation_of(t.trial_id) == 'entropy_only'
    assert sensitivity_of(t.trial_id) == 'rmin0.6'
    assert radius_map_of(t.trial_id) == 'affine'


def test_trial_meta_records_only_when_variant():
    d0 = trial_meta_yaml_dict(_trial(), wall_clock_s=5.0, bag_status='complete')
    assert set(d0) == {'scenario', 'baseline', 'fault_class', 'fault_variant', 'seed', 'wall_clock_s', 'bag_status'}
    d1 = trial_meta_yaml_dict(_trial(variant='rel-right'), wall_clock_s=5.0, bag_status='complete')
    assert d1['utterance_variant'] == 'rel-right'
    assert d1['utterance'] == '오른쪽으로 가줘'
    # 발화 변형 키가 있는 trial_meta 도 로더가 거부하지 않는다.
    from eval_metrics.trial_meta import load_trial_metadata
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / 'trial_meta.yaml'
        p.write_text(yaml.safe_dump(d1, allow_unicode=True), encoding='utf-8')
        assert load_trial_metadata(p).scenario == 'S6'


def test_grid_expansion_by_variant():
    cfg = RunConfig(scenarios=['S5'], baselines=['b1a', 'b2'], faults=[_fault_name()],
                    n_episodes=2, output_root=Path('results/trials'),
                    utterance_variants=('none', 'rel-right', 'rel-forward'))
    trials = select_trials(cfg)
    assert len(trials) == 2 * 2 * 3
    assert len({t.trial_id for t in trials}) == len(trials)
    assert {t.utterance_variant for t in trials} == {'none', 'rel-right', 'rel-forward'}
    plan = plan_to_json_obj(plan_run(cfg))
    assert {it['utterance_variant'] for it in plan['trials']} == {'none', 'rel-right', 'rel-forward'}


def test_grid_default_unchanged_when_no_axis():
    cfg = RunConfig(scenarios=['S6'], baselines=['b2'], faults=[_fault_name()],
                    n_episodes=1, output_root=Path('results/trials'))
    trials = select_trials(cfg)
    assert [t.utterance_variant for t in trials] == ['none']
    assert all('__v-' not in t.trial_id for t in trials)


def test_run_grid_cli_expansion_and_command():
    a = run_grid._parse_args(['--utterance-variant', 'rel-right', 'rel-forward'])
    assert a.utterance_variants == ['rel-right', 'rel-forward']
    assert run_grid._parse_args([]).utterance_variants is None
    # 미지정 → 플래그 없음, 'none' 단독 → 플래그 없음(기본과 같음), 변형 → 플래그 전달.
    assert not any('--utterance-variant' in p for p in run_grid._build_grid_args(run_grid._parse_args([])))
    assert not any('--utterance-variant' in p for p in
                   run_grid._build_grid_args(run_grid._parse_args(['--utterance-variant', 'none'])))
    parts = run_grid._build_grid_args(run_grid._parse_args(
        ['--scenarios', 'S6', '--baselines', 'b2', '--faults', _fault_name(),
         '--utterance-variant', 'rel-right', 'rel-forward']))
    assert '--utterance-variant rel-right rel-forward' in parts


def test_run_grid_run_one_cmdline(monkeypatch):
    calls = []
    monkeypatch.setattr(run_grid.subprocess, 'run',
                        lambda cmd, **kw: calls.append(cmd) or type('R', (), {'returncode': 0})())
    item = {'scenario': 'S6', 'baseline': 'b2', 'fault': _fault_name(), 'episode': 0,
            'trial_id': 'x', 'status': 'pending'}
    run_grid.run_one('c', dict(item), 'out', 'gemma-4-e4b', 60.0)
    run_grid.run_one('c', dict(item, utterance_variant='none'), 'out', 'gemma-4-e4b', 60.0)
    run_grid.run_one('c', dict(item, utterance_variant='rel-right'), 'out', 'gemma-4-e4b', 60.0)
    assert calls[0][-1] == calls[1][-1]  # 기본은 명령줄 불변
    assert '--utterance-variant' not in calls[0][-1]
    assert calls[2][-1].count('--utterance-variant rel-right') == 1
