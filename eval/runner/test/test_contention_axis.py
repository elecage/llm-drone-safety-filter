"""자원 경합 축 (ADR-0051 D20, 심사자 R2-18 축소판)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import yaml

from eval_baselines.schemas import BaselineMode
from eval_faults.cpu_load_node import CPU_LOAD_LEVELS, UTIL_TOPIC
from eval_faults.fault_scenario import FaultChannel
from eval_runner.bag_integrity import BAG_STATUS_INCOMPLETE, check_bag_integrity
from eval_runner.launch_composition import (
    NODE_NAME_CPU_LOAD,
    NOMINAL_TWIST_TOPIC,
    compose_trial_node_specs,
)
from eval_runner.metrics_aggregator import condition_of, contention_of, radius_map_of, sensitivity_of
from eval_runner.run_one import build_trial_from_coords
from eval_runner.runner import RunConfig, plan_run, plan_to_json_obj, select_trials
from eval_runner.schemas import CONTENTION_IDS, CONTENTION_UTIL_TOPIC


def _trial(cont='none'):
    return build_trial_from_coords('S6', 'b2', 'none_baseline', 0, contention=cont)


def test_ids_match_load_node():
    assert CONTENTION_IDS == ('none',) + CPU_LOAD_LEVELS
    assert CONTENTION_UTIL_TOPIC == UTIL_TOPIC


def test_suffix_last_and_parsers():
    assert '__l-' not in _trial().trial_id
    t = replace(_trial('cpu-all'), radius_map='pow-hold', sensitivity='gamma2')
    assert t.trial_id.endswith('__m-pow-hold__p-gamma2__l-cpu-all')
    assert contention_of(t.trial_id) == 'cpu-all'
    assert sensitivity_of(t.trial_id) == 'gamma2'           # 뒤의 __l- 를 떼고 읽는다
    assert radius_map_of(t.trial_id) == 'pow-hold'
    assert condition_of(t.trial_id) == 'm-pow-hold__p-gamma2__l-cpu-all'
    assert contention_of(_trial().trial_id) == 'none'


def test_launch_adds_load_node_and_records():
    specs = compose_trial_node_specs(_trial('cpu-all'))
    names = {s.name: s for s in specs}
    assert names[NODE_NAME_CPU_LOAD].parameters == {'level': 'cpu-all'}
    rec = next(s for s in specs if s.kind == 'process' and 'topics' in s.parameters).parameters['topics']
    assert CONTENTION_UTIL_TOPIC in rec and NOMINAL_TWIST_TOPIC in rec
    base = compose_trial_node_specs(_trial())
    assert NODE_NAME_CPU_LOAD not in {s.name for s in base}
    rec0 = next(s for s in base if s.kind == 'process' and 'topics' in s.parameters).parameters['topics']
    assert NOMINAL_TWIST_TOPIC not in rec0                   # 기존 기록 구성 불변


def _f32(x):
    import struct
    return b'\x00\x01\x00\x00' + struct.pack('<f', x)


def _bag(tmp_path, name, counts, util=()):
    import sqlite3
    d = tmp_path / name
    d.mkdir(parents=True)
    info = {'rosbag2_bagfile_information': {'topics_with_message_count': [
        {'topic_metadata': {'name': t}, 'message_count': n} for t, n in counts.items()]}}
    (d / 'metadata.yaml').write_text(yaml.safe_dump(info), encoding='utf-8')
    con = sqlite3.connect(d / 'bag_0.db3')
    con.execute('create table topics (id integer primary key, name text)')
    con.execute('create table messages (id integer primary key, topic_id integer, timestamp integer, data blob)')
    con.execute('insert into topics values (1, ?)', (CONTENTION_UTIL_TOPIC,))
    for i, u in enumerate(util):
        con.execute('insert into messages (topic_id, timestamp, data) values (1, ?, ?)', (i, _f32(u)))
    con.commit()
    con.close()
    return d


BASE = {'/fmu/out/vehicle_local_position_v1': 50, '/cmd/trajectory_setpoint_safe': 50,
        '/intent/estimator/report': 50, '/clock': 50, '/intent/grounding_confidence': 50}
FULL = {**BASE, CONTENTION_UTIL_TOPIC: 5, NOMINAL_TWIST_TOPIC: 50}


def _d20(r):
    return [x for x in r.reasons if 'ADR-0051 D20' in x]


def test_integrity_requires_load_evidence(tmp_path):
    name = 'S6__b2__none__none__ep00__l-cpu-all'
    r = check_bag_integrity(_bag(tmp_path, name, BASE), BaselineMode.B2, FaultChannel.NONE)
    assert r.status == BAG_STATUS_INCOMPLETE
    assert any('부하가 기록되지 않음' in x for x in r.reasons)
    assert any('필터 처리 지연 측정 불가' in x for x in r.reasons)


def test_integrity_checks_utilization_matches_level(tmp_path):
    """수준을 잘못 읽은 노드(대조군 포화·부하 누락)를 사용률 값으로 거른다 — Codex 리뷰 #539."""
    ok_all = _bag(tmp_path / 'a', 'S6__b2__none__none__ep00__l-cpu-all', FULL, [0.98, 0.99, 1.0, 0.97, 0.99])
    ok_zero = _bag(tmp_path / 'b', 'S6__b2__none__none__ep00__l-cpu-0', FULL, [0.2, 0.3, 0.25, 0.2, 0.3])
    bad_zero = _bag(tmp_path / 'c', 'S6__b2__none__none__ep00__l-cpu-0', FULL, [0.99, 0.98, 1.0, 0.99, 0.97])
    bad_all = _bag(tmp_path / 'd', 'S6__b2__none__none__ep00__l-cpu-all', FULL, [0.2, 0.3, 0.25, 0.2, 0.3])
    chk = lambda d: _d20(check_bag_integrity(d, BaselineMode.B2, FaultChannel.NONE))  # noqa: E731
    assert chk(ok_all) == [] and chk(ok_zero) == []
    assert any('대조군 오염' in x for x in chk(bad_zero))
    assert any('부하가 걸리지 않음' in x for x in chk(bad_all))


def test_non_contention_trial_unaffected(tmp_path):
    r = check_bag_integrity(_bag(tmp_path, 'S6__b2__none__none__ep00', BASE), BaselineMode.B2,
                            FaultChannel.NONE)
    assert not any('ADR-0051 D20' in x for x in r.reasons)


def test_control_level_same_recording():
    """대조군 cpu-0 은 부하 시행과 같은 노드·기록 구성 — 차이는 작업 프로세스 수뿐."""
    a = compose_trial_node_specs(_trial('cpu-0'))
    b = compose_trial_node_specs(_trial('cpu-all'))
    rec = [next(s for s in x if s.kind == 'process' and 'topics' in s.parameters).parameters['topics']
           for x in (a, b)]
    assert rec[0] == rec[1]
    assert {s.name for s in a} == {s.name for s in b}


def test_grid_expansion_pairs_seed():
    levels = ('cpu-0', 'cpu-all')
    cfg = RunConfig(scenarios=['S5', 'S6'], baselines=['b2'], faults=['none_baseline'], n_episodes=3,
                    output_root=Path('x'), contentions=levels)
    trials = select_trials(cfg)
    assert len(trials) == 12 and len({t.trial_id for t in trials}) == 12
    assert {it['contention'] for it in plan_to_json_obj(plan_run(cfg))['trials']} == set(levels)
    seeds = {}
    for t in trials:
        seeds.setdefault((t.scenario_id, t.episode_id), set()).add(t.seed)
    assert all(len(v) == 1 for v in seeds.values())         # 부하 유무가 같은 실현을 공유(짝지은 비교)
