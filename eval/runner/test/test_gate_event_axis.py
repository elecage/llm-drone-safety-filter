"""게이트 사양 상태 주입 축 (ADR-0051 D15 수준 2)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from eval_runner.launch_composition import (
    GATE_EVENT_TOPICS,
    NODE_NAME_GATE_EVENT,
    compose_trial_node_specs,
)
from eval_runner.metrics_aggregator import radius_map_of
from eval_runner.run_one import build_trial_from_coords
from eval_runner.runner import RunConfig, plan_run, plan_to_json_obj, select_trials


def _trial(baseline='b4', ev='none'):
    return build_trial_from_coords('S6', baseline, 'none_baseline', 0, gate_event=ev)


def test_suffix_and_default():
    assert '__g-' not in _trial().trial_id
    t = replace(_trial(ev='phi5'), radius_map='pow-hold', user_disturbance='L1')
    assert t.trial_id.endswith('__m-pow-hold__g-phi5__u-L1')
    assert radius_map_of(t.trial_id) == 'pow-hold'


@pytest.mark.parametrize('ev', ['phi5', 'phi6', 'phi7', 'phi8'])
def test_launch_adds_injector_and_records_topic(ev):
    specs = compose_trial_node_specs(_trial(ev=ev))
    names = {s.name: s for s in specs}
    assert names[NODE_NAME_GATE_EVENT].parameters == {'event': ev}
    rec = next(s for s in specs if s.kind == 'process').parameters['topics']
    assert GATE_EVENT_TOPICS[ev] in rec


def test_non_gate_baseline_rejected():
    with pytest.raises(ValueError):
        compose_trial_node_specs(_trial(baseline='b2', ev='phi5'))


def test_grid_expansion():
    cfg = RunConfig(scenarios=['S6'], baselines=['b4'], faults=['none_baseline'], n_episodes=5,
                    output_root=Path('x'), gate_events=('phi5', 'phi6', 'phi7', 'phi8'))
    trials = select_trials(cfg)
    assert len(trials) == 20 and len({t.trial_id for t in trials}) == 20
    assert {it['gate_event'] for it in plan_to_json_obj(plan_run(cfg))['trials']} == {
        'phi5', 'phi6', 'phi7', 'phi8'}
