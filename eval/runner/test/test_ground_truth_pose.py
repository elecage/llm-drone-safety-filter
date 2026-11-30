"""드론 참 위치 기록 플래그 — 기본 끔·launch 구성·계획·run_grid 명령줄 (ADR-0051 D35)."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest

from eval_faults.fault_scenario import load_fault_scenario
from eval_runner.bag_integrity import bag_topic_counts
from eval_runner.grid import default_fault_scenario_paths
from eval_runner.launch_composition import (
    GZ_POSE_RELAY_PORT,
    NODE_NAME_GT_POSE,
    compose_trial_node_specs,
)
from eval_runner.run_one import build_trial_from_coords
from eval_runner.runner import RunConfig, plan_run, plan_to_json_obj, select_trials
from eval_runner.schemas import GROUND_TRUTH_POSE_TOPIC, GROUND_TRUTH_TIMING_TOPIC

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'scripts'))
import run_grid  # noqa: E402


def _fault_name() -> str:
    return load_fault_scenario(default_fault_scenario_paths()[0]).name


def _trial(**kw):
    return build_trial_from_coords('S6', 'b1a', _fault_name(), 2, **kw)


def _record_topics(trial):
    return next(s for s in compose_trial_node_specs(trial) if s.kind == 'process').parameters['topics']


def test_default_off_and_launch_unchanged():
    t = _trial()
    assert t.ground_truth_pose is False
    names = [s.name for s in compose_trial_node_specs(t)]
    assert NODE_NAME_GT_POSE not in names
    topics = _record_topics(t)
    assert GROUND_TRUTH_POSE_TOPIC not in topics and GROUND_TRUTH_TIMING_TOPIC not in topics


def test_on_adds_relay_node_and_record_topics_only():
    off, on = _trial(), _trial(ground_truth_pose=True)
    assert on.trial_id == off.trial_id and on.seed == off.seed  # 기록만 — 식별자·seed 불변
    s_off = compose_trial_node_specs(off)
    s_on = compose_trial_node_specs(on)
    extra = [s for s in s_on if s.name not in {x.name for x in s_off}]
    assert [s.name for s in extra] == [NODE_NAME_GT_POSE]
    node = extra[0]
    assert (node.package, node.executable) == ('g1_offboard', 'gz_pose_relay_node')
    assert node.parameters['output_topic'] == GROUND_TRUTH_POSE_TOPIC
    assert node.parameters['relay_port'] == GZ_POSE_RELAY_PORT
    # 다른 노드 파라미터는 그대로(비행 경로 불변)
    for a in s_off:
        if a.kind == 'node':
            assert next(b for b in s_on if b.name == a.name).parameters == a.parameters
    t_off, t_on = _record_topics(off), _record_topics(on)
    assert [x for x in t_on if x not in t_off] == [GROUND_TRUTH_POSE_TOPIC, GROUND_TRUTH_TIMING_TOPIC]
    assert [x for x in t_on if x in t_off] == list(t_off)


def test_flag_type_checked():
    with pytest.raises(TypeError):
        replace(_trial(), ground_truth_pose='yes')


def test_plan_carries_flag():
    cfg = RunConfig(scenarios=['S5', 'S6'], baselines=['b1a'], faults=[_fault_name()], n_episodes=5,
                    output_root=Path('results/trials'), ground_truth_pose=True)
    trials = select_trials(cfg)
    assert len(trials) == 10 and all(t.ground_truth_pose for t in trials)
    plan = plan_to_json_obj(plan_run(cfg))
    assert all(it['ground_truth_pose'] is True for it in plan['trials'])
    cfg0 = replace(cfg, ground_truth_pose=False)
    assert all(it['ground_truth_pose'] is False for it in plan_to_json_obj(plan_run(cfg0))['trials'])


def test_run_grid_cmdline_byte_identical_when_off(monkeypatch):
    calls = []
    monkeypatch.setattr(run_grid.subprocess, 'run',
                        lambda cmd, **kw: calls.append(cmd) or type('R', (), {'returncode': 0})())
    item = {'scenario': 'S6', 'baseline': 'b1a', 'fault': _fault_name(), 'episode': 0,
            'trial_id': 'x', 'status': 'pending'}
    run_grid.run_one('c', dict(item), 'out', 'gemma-4-e4b', 60.0)
    run_grid.run_one('c', dict(item, ground_truth_pose=False), 'out', 'gemma-4-e4b', 60.0)
    run_grid.run_one('c', dict(item, ground_truth_pose=True), 'out', 'gemma-4-e4b', 60.0)
    assert calls[0][-1] == calls[1][-1]
    assert '--ground-truth-pose' not in calls[0][-1]
    assert calls[2][-1].count('--ground-truth-pose') == 1


def test_grid_args_flag():
    args = run_grid._parse_args(['--track-b', '--scenarios', 'S5', '--user-disturbance', 'A05', 'A10',
                                 '--ground-truth-pose'])
    run_grid._apply_track_b_defaults(args)
    parts = run_grid._build_grid_args(args)
    assert '--ground-truth-pose' in parts and '--user-disturbance A05 A10' in parts
    args0 = run_grid._parse_args(['--track-b'])
    assert '--ground-truth-pose' not in run_grid._build_grid_args(args0)


def test_bag_topic_counts(tmp_path):
    assert bag_topic_counts(tmp_path) == {}
    (tmp_path / 'metadata.yaml').write_text(
        'rosbag2_bagfile_information:\n  topics_with_message_count:\n'
        f'    - topic_metadata: {{name: {GROUND_TRUTH_POSE_TOPIC}}}\n      message_count: 1234\n')
    assert bag_topic_counts(tmp_path) == {GROUND_TRUTH_POSE_TOPIC: 1234}
