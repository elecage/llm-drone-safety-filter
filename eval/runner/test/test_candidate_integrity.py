"""후보 정형·검출기 섭동 시행 bag 무결성 — 적용 증거 (ADR-0051 D13·D21, Codex 리뷰 #541)."""

from __future__ import annotations

import sqlite3

import yaml

from eval_baselines.schemas import BaselineMode
from eval_faults.candidate_shaper import APPLIED_TOPIC
from eval_faults.fault_scenario import FaultChannel
from eval_runner.bag_integrity import BAG_STATUS_INCOMPLETE, check_bag_integrity
from eval_runner.launch_composition import compose_trial_node_specs
from eval_runner.run_one import build_trial_from_coords
from eval_runner.schemas import CANDIDATE_APPLIED_TOPIC

SHAPED = '/intent/ovd/detections_shaped'
BASE = {'/fmu/out/vehicle_local_position_v1': 50, '/cmd/trajectory_setpoint_safe': 50,
        '/intent/estimator/report': 50, '/clock': 50, '/intent/grounding_confidence': 50}
NAME = 'S6__b2__none__none__ep00__k-miss-p30'


def _i32(v):
    return b'\x00\x01\x00\x00' + int(v).to_bytes(4, 'little', signed=True)


def _bag(tmp_path, name, counts, applied=()):
    d = tmp_path / name
    d.mkdir(parents=True)
    info = {'rosbag2_bagfile_information': {'topics_with_message_count': [
        {'topic_metadata': {'name': t}, 'message_count': n} for t, n in counts.items()]}}
    (d / 'metadata.yaml').write_text(yaml.safe_dump(info), encoding='utf-8')
    con = sqlite3.connect(d / 'bag_0.db3')
    con.execute('create table topics (id integer primary key, name text)')
    con.execute('create table messages (id integer primary key, topic_id integer, timestamp integer, data blob)')
    con.execute('insert into topics values (1, ?)', (CANDIDATE_APPLIED_TOPIC,))
    for i, v in enumerate(applied):
        con.execute('insert into messages (topic_id, timestamp, data) values (1, ?, ?)', (i, _i32(v)))
    con.commit()
    con.close()
    return d


def _d(r):
    return [x for x in r.reasons if 'D13·D21' in x]


def _check(d):
    return check_bag_integrity(d, BaselineMode.B2, FaultChannel.NONE)


def test_topic_constant_matches_node():
    assert CANDIDATE_APPLIED_TOPIC == APPLIED_TOPIC


def test_launch_records_applied_topic():
    t = build_trial_from_coords('S6', 'b2', 'none_baseline', 0, candidate_profile='miss-p30')
    rec = next(s for s in compose_trial_node_specs(t) if s.kind == 'process' and 'topics' in s.parameters)
    assert SHAPED in rec.parameters['topics'] and CANDIDATE_APPLIED_TOPIC in rec.parameters['topics']


def test_applied_evidence_required(tmp_path):
    full = {**BASE, SHAPED: 100, CANDIDATE_APPLIED_TOPIC: 3}
    assert _d(_check(_bag(tmp_path / 'ok', NAME, full, [0, 4, 9]))) == []
    r = _check(_bag(tmp_path / 'zero', NAME, full, [0, 0, 0]))
    assert r.status == BAG_STATUS_INCOMPLETE and any('한 프레임도 적용되지 않음' in x for x in r.reasons)
    r = _check(_bag(tmp_path / 'noshape', NAME, BASE))
    assert any('정형 노드 출력 없음' in x for x in r.reasons)
    r = _check(_bag(tmp_path / 'nocount', NAME, {**BASE, SHAPED: 100}))
    assert any('적용 계수가 기록되지 않음' in x for x in r.reasons)


def test_non_candidate_trial_unaffected(tmp_path):
    r = _check(_bag(tmp_path, 'S6__b2__none__none__ep00', BASE))
    assert _d(r) == []
