"""게이트 상태 입력 계약 tier2_status — 기본 legacy 불변 · fail_closed 구성 · 계획 · run_grid 명령줄 (ADR-0051 D45)."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest

from eval_faults.fault_scenario import load_fault_scenario
from eval_runner.grid import default_fault_scenario_paths
from eval_runner.launch_composition import (
    NODE_NAME_TIER2_STATUS,
    TIER1_ACTIVE_TOPIC,
    TIER2_BATTERY_TOPIC,
    TIER2_LINK_LOST_TOPIC,
    compose_trial_node_specs,
    expected_node_count,
)
from eval_runner.run_one import build_trial_from_coords
from eval_runner.runner import RunConfig, plan_run, plan_to_json_obj
from eval_runner.schemas import TIER2_STATUS_IDS

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'scripts'))
import run_grid  # noqa: E402


def _fault_name() -> str:
    return load_fault_scenario(default_fault_scenario_paths()[0]).name


def _b4(**kw):
    return build_trial_from_coords('S6', 'b4', 'none_baseline', 0, **kw)


def _spec(specs, name):
    return next(s for s in specs if s.name == name)


def _record_topics(trial):
    return next(s for s in compose_trial_node_specs(trial) if s.kind == 'process').parameters['topics']


def test_ids_and_default_is_legacy():
    assert TIER2_STATUS_IDS == ('legacy', 'fail_closed')
    assert _b4().tier2_status == 'legacy'


def test_legacy_composition_unchanged():
    """기본(legacy) 구성은 상태 어댑터가 없고, 게이트·Tier 1 파라미터에 새 키가 없다."""
    specs = compose_trial_node_specs(_b4())
    names = [s.name for s in specs]
    assert NODE_NAME_TIER2_STATUS not in names
    assert _spec(specs, 'tier2_gate').parameters.get('status_fail_closed') is None
    assert 'publish_heartbeat' not in _spec(specs, 'tier1_filter').parameters
    assert len(specs) == expected_node_count(_b4())
    assert TIER2_BATTERY_TOPIC not in _record_topics(_b4())


def test_fail_closed_adds_status_adapter_heartbeat_and_gate_flag():
    t = _b4(tier2_status='fail_closed')
    specs = compose_trial_node_specs(t)
    adapter = _spec(specs, NODE_NAME_TIER2_STATUS)
    assert adapter.package == 'tier2_gate' and adapter.executable == 'status_adapter'
    assert adapter.parameters['link_loss_s'] == 3.0
    assert 'use_sim_time' not in adapter.parameters  # launch_description 이 잠근다
    gate = _spec(specs, 'tier2_gate').parameters
    assert gate['status_fail_closed'] is True
    assert gate['status_stale_s'] == 1.0
    assert _spec(specs, 'tier1_filter').parameters['publish_heartbeat'] is True
    assert _spec(specs, 'tier1_filter').parameters['heartbeat_topic'] == TIER1_ACTIVE_TOPIC


def test_fail_closed_count_and_bag_topics():
    t = _b4(tier2_status='fail_closed')
    assert len(compose_trial_node_specs(t)) == expected_node_count(t)
    assert expected_node_count(t) == expected_node_count(_b4()) + 1
    topics = _record_topics(t)
    for topic in (TIER2_BATTERY_TOPIC, TIER2_LINK_LOST_TOPIC, TIER1_ACTIVE_TOPIC):
        assert topic in topics


def test_seed_and_trial_id_unchanged_by_contract():
    """계약은 비행 경로 seed·trial_id 를 바꾸지 않는다(run 폴더로 구분)."""
    legacy, closed = _b4(), _b4(tier2_status='fail_closed')
    assert legacy.seed == closed.seed
    assert legacy.trial_id == closed.trial_id


def test_fail_closed_rejected_for_non_b4_baseline():
    with pytest.raises(ValueError, match='B4'):
        build_trial_from_coords('S6', 'b1a', _fault_name(), 0, tier2_status='fail_closed')


def test_invalid_value_rejected():
    with pytest.raises(ValueError):
        _b4(tier2_status='bogus')


def test_plan_expands_contract_to_b4_cells_and_json_key():
    config = RunConfig(
        scenarios=('S6',), baselines=('b4',), faults=(_fault_name(),), n_episodes=1,
        output_root=Path('results/trials'), tier2_status='fail_closed',
    )
    plan = plan_run(config)
    assert plan and all(item.trial.tier2_status == 'fail_closed' for item in plan)
    obj = plan_to_json_obj(plan)
    assert obj['trials'][0]['tier2_status'] == 'fail_closed'


def test_run_grid_cmdline_byte_identical_when_legacy(monkeypatch):
    calls = []
    monkeypatch.setattr(run_grid.subprocess, 'run',
                        lambda cmd, **kw: calls.append(cmd) or type('R', (), {'returncode': 0})())
    item = {'scenario': 'S6', 'baseline': 'b4', 'fault': _fault_name(), 'episode': 0,
            'trial_id': 'x', 'status': 'pending'}
    run_grid.run_one('c', dict(item), 'out', 'gemma-4-e4b', 60.0)
    run_grid.run_one('c', dict(item, tier2_status='legacy'), 'out', 'gemma-4-e4b', 60.0)
    run_grid.run_one('c', dict(item, tier2_status='fail_closed'), 'out', 'gemma-4-e4b', 60.0)
    assert calls[0][-1] == calls[1][-1]
    assert '--tier2-status' not in calls[0][-1]
    assert calls[2][-1].count('--tier2-status fail_closed') == 1


def test_grid_args_flag_carries_contract_only_when_set():
    args = run_grid._parse_args(['--scenarios', 'S6', '--baselines', 'b4', '--tier2-status', 'fail_closed'])
    assert '--tier2-status fail_closed' in run_grid._build_grid_args(args)
    args0 = run_grid._parse_args(['--scenarios', 'S6', '--baselines', 'b4'])
    assert not any('--tier2-status' in p for p in run_grid._build_grid_args(args0))


def test_replace_keeps_contract_frozen_dataclass_semantics():
    t = _b4()
    assert replace(t, tier2_status='fail_closed').tier2_status == 'fail_closed'
    assert t.tier2_status == 'legacy'
