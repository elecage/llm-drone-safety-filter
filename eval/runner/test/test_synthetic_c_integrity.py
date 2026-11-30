"""합성 신뢰도 시행 bag 무결성 — 프로파일 재생·반영 증거 (ADR-0051 합성 신뢰도 재생 결함)."""

from __future__ import annotations

import sqlite3
import struct

import yaml

from eval_baselines.schemas import BaselineMode
from eval_faults.fault_scenario import FaultChannel
from eval_runner.bag_integrity import BAG_STATUS_INCOMPLETE, check_bag_integrity
from eval_runner.launch_composition import (
    NODE_NAME_CONF_PUBLISHER,
    NODE_NAME_ESTIMATOR,
    SYNTHETIC_C_TOPIC,
    compose_trial_node_specs,
)
from eval_runner.run_one import build_trial_from_coords

C_TILDE = '/intent/grounding_confidence'
BASE = {'/fmu/out/vehicle_local_position_v1': 50, '/cmd/trajectory_setpoint_safe': 50,
        '/intent/estimator/report': 50, '/clock': 50, C_TILDE: 50, '/tier1/enforced_radius': 50}
NAME = 'S6__b2__hallucination__position_worst_user_direct__ep00__c-{}'


def _f32(v):
    return b'\x00\x01\x00\x00' + struct.pack('<f', v)


def _bag(tmp_path, profile, raw, c_tilde, extra_suffix='', clock=()):
    d = tmp_path / (NAME.format(profile) + extra_suffix)
    d.mkdir(parents=True)
    counts = {**BASE, SYNTHETIC_C_TOPIC: len(raw)} if raw else dict(BASE)
    info = {'rosbag2_bagfile_information': {'topics_with_message_count': [
        {'topic_metadata': {'name': t}, 'message_count': n} for t, n in counts.items()]}}
    (d / 'metadata.yaml').write_text(yaml.safe_dump(info), encoding='utf-8')
    con = sqlite3.connect(d / 'bag_0.db3')
    con.execute('create table topics (id integer primary key, name text)')
    con.execute('create table messages (id integer primary key, topic_id integer, timestamp integer, data blob)')
    con.execute('insert into topics values (1, ?)', (SYNTHETIC_C_TOPIC,))
    con.execute('insert into topics values (2, ?)', (C_TILDE,))
    con.execute('insert into topics values (3, ?)', ('/clock',))
    for t, v in raw:
        con.execute('insert into messages (topic_id, timestamp, data) values (1, ?, ?)', (int(t * 1e9), _f32(v)))
    for rec_s, sim_s in clock:
        sec = int(sim_s)
        blob = b'\x00\x01\x00\x00' + struct.pack('<iI', sec, int(round((sim_s - sec) * 1e9)))
        con.execute('insert into messages (topic_id, timestamp, data) values (3, ?, ?)', (int(rec_s * 1e9), blob))
    for t, v in c_tilde:
        con.execute('insert into messages (topic_id, timestamp, data) values (2, ?, ?)', (int(t * 1e9), _f32(v)))
    con.commit()
    con.close()
    return d


def _check(d):
    return check_bag_integrity(d, BaselineMode.B2, FaultChannel.HALLUCINATION)


def _mine(r):
    return [x for x in r.reasons if '합성 신뢰도 재생 결함' in x]


def _follow(values, t0=100.0, rate_max=0.5556, dt=0.1):
    """원시 c 값 열(0.1 s 간격, None = 정지)을 따라가는 변화율 제한 출력 [(시각, c̃)] — 재생 전 초기값 1."""
    out, c, last = [(t0 - 0.5, 1.0)], 1.0, 1.0
    for k, v in enumerate(values):
        if v is not None:
            last = v
        c += max(-rate_max * dt, min(rate_max * dt, last - c))
        out.append((t0 + k * dt + 0.1, c))
    return out


def _const(v, dur=35.0, rate=10):
    return [(100.0 + k / rate, v) for k in range(int(dur * rate))]


def test_launch_wires_wait_and_records_raw():
    t = build_trial_from_coords('S6', 'b2', 'hallucination_position_worst_user_direct', 0, confidence_source='synthetic:c_stall')
    specs = compose_trial_node_specs(t)
    pub = next(s for s in specs if s.name == NODE_NAME_CONF_PUBLISHER)
    assert pub.parameters['wait_for_subscriber_node'] == f'{NODE_NAME_ESTIMATOR},rosbag2_recorder'
    rec = next(s for s in specs if s.kind == 'process' and 'topics' in s.parameters)
    assert SYNTHETIC_C_TOPIC in rec.parameters['topics']
    live = build_trial_from_coords('S6', 'b2', 'hallucination_position_worst_user_direct', 0)
    rec = next(s for s in compose_trial_node_specs(live) if s.kind == 'process' and 'topics' in s.parameters)
    assert SYNTHETIC_C_TOPIC not in rec.parameters['topics']


def test_correct_playback_passes(tmp_path):
    r = _check(_bag(tmp_path, 'c_constant_mid', _const(0.5), _follow([0.5] * 350)))
    assert _mine(r) == []


def test_collapsed_playback_is_incomplete(tmp_path):
    """종전 결함 재현 — 최종값 한 번, 추정기는 기본값 1 에 머묾."""
    r = _check(_bag(tmp_path, 'c_constant_mid', [(100.0, 0.5)], [(100.0 + k / 10, 1.0) for k in range(350)]))
    assert r.status == BAG_STATUS_INCOMPLETE
    assert any('재생이' in x for x in _mine(r)) and any('반영되지 않음' in x for x in _mine(r))
    r = _check(_bag(tmp_path / 'none', 'c_stall', [], [(100.0 + k / 10, 1.0) for k in range(350)]))
    assert any('재생되지 않음' in x for x in _mine(r))


def test_stall_gap_required(tmp_path):
    seq = [None if 80 <= k < 160 else 0.5 for k in range(350)]
    raw = [(100.0 + k / 10, v) for k, v in enumerate(seq) if v is not None]
    assert _mine(_check(_bag(tmp_path / 'ok', 'c_stall', raw, _follow(seq)))) == []
    r = _check(_bag(tmp_path / 'bad', 'c_stall', _const(0.5), _follow([0.5] * 350)))
    assert any('정지가 재생되지 않음' in x for x in _mine(r))


def test_suffix_order_and_constant_one(tmp_path):
    # 민감도 접미 뒤에 붙어도 프로파일 이름을 읽는다. c=1 은 기본값과 같아도 원시 재생 기록은 요구한다.
    d = _bag(tmp_path, 'c_constant_1', _const(1.0), _follow([1.0] * 350), extra_suffix='__p-umax0.8')
    assert _mine(_check(d)) == []
    r = _check(_bag(tmp_path / 'x', 'c_constant_1', [], _follow([1.0] * 350)))
    assert _mine(r) != []


def test_live_trial_unaffected(tmp_path):
    d = tmp_path / 'S6__b2__hallucination__position_worst_user_direct__ep00'
    d.mkdir()
    info = {'rosbag2_bagfile_information': {'topics_with_message_count': [
        {'topic_metadata': {'name': t}, 'message_count': n} for t, n in BASE.items()]}}
    (d / 'metadata.yaml').write_text(yaml.safe_dump(info), encoding='utf-8')
    assert _mine(_check(d)) == []



def test_stall_judged_on_sim_time(tmp_path):
    """발행 노드는 시뮬 시각으로 재생한다. 기록 시각(벽시계)이 시뮬 시각보다 10 % 빠르면 벽시계 기준으로는
    정지 구간 경계가 밀려 정상 재생도 걸린다 — 기록된 /clock 으로 맞춰 판정한다(태그 8 스모크)."""
    stretch = 1.1
    raw_sim = [(k / 10, 0.5) for k in range(350) if not (80 <= k < 160)]
    raw = [(100.0 + t * stretch, v) for t, v in raw_sim]
    clock = [(100.0 + (k / 100) * stretch, 5000.0 + k / 100) for k in range(-50, 3600)]
    seq = [None if 80 <= k < 160 else 0.5 for k in range(350)]
    est = [(100.0 + (t - 100.0) * stretch, v) for t, v in _follow(seq)]
    assert _mine(_check(_bag(tmp_path / 'sim', 'c_stall', raw, est, clock=clock))) == []
    r = _check(_bag(tmp_path / 'wall', 'c_stall', raw, est))
    assert any('정지가 재생되지 않음' in x for x in _mine(r))


def test_oscillation_stuck_at_zero_is_incomplete(tmp_path):
    """Codex 리뷰 #582 — 원시 재생은 정상이어도 추정기 출력이 0 에 멈추면 미완료."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'intent' / 'confidence'))
    from intent_confidence.c_profile import load_scenario, scenario_path, value_at
    sc = load_scenario(scenario_path('c_oscillate'))
    seq = [value_at(sc, k / 10) for k in range(int(sc.session_end_s * 10))]
    raw = [(100.0 + k / 10, v) for k, v in enumerate(seq)]
    assert _mine(_check(_bag(tmp_path / 'ok', 'c_oscillate', raw, _follow(seq)))) == []
    stuck = [(100.0 + k / 10, 1.0 if k < 20 else 0.0) for k in range(len(seq))]
    r = _check(_bag(tmp_path / 'stuck', 'c_oscillate', raw, stuck))
    assert r.status == BAG_STATUS_INCOMPLETE and any('따르지 않음' in x for x in _mine(r))


def test_same_clock_samples_keep_receive_order(tmp_path):
    """태그 8 셀 S rmin0.6 c_constant_mid 오탐 — 추정기 출력 기록이 0.7 s 늦게 붙어 첫 두 표본(0.81 → 0.71)이
    같은 /clock 값에 매핑됐다. (시각, 값) 정렬은 0.71 을 앞에 두어 0.81 을 범위 이탈로 판정했다. 받은 순서를 유지한다."""
    raw = _const(0.5)
    clock = [(99.5 + k / 10, 4999.5 + k / 10) for k in range(360)]
    est = [(100.72, 0.81), (100.76, 0.71)]
    c = 0.71
    for k in range(1, 340):
        c = max(0.5, c - 0.0417)
        est.append((100.76 + k / 10, c))
    assert _mine(_check(_bag(tmp_path, 'c_constant_mid', raw, est, clock=clock))) == []
    # 실제로 값이 되돌아 오르는 출력은 여전히 걸린다.
    bad = est[:5] + [(est[5][0], 0.95)] + est[6:]
    assert any('벗어남' in x for x in _mine(_check(_bag(tmp_path / 'bad', 'c_constant_mid', raw, bad, clock=clock))))
