"""게이트 사양 종단 시행 bag 무결성 (ADR-0051 D15, Codex 리뷰 #532·#535·#536).

사양 발동은 게이트 자신의 결정 기록(위반 목록)으로 확인한다 — 기록기 시각으로는 게이트 콜백 순서를 알 수
없다(#536). 시험 bag 은 rosbag2 sqlite 형식을 흉내 내고 결정은 ``std_msgs/String`` CDR 로 직렬화한다.
"""

from __future__ import annotations

import ast
import json
import sqlite3
import sys
from pathlib import Path

import pytest
import yaml

from eval_baselines.schemas import BaselineMode
from eval_faults.fault_scenario import FaultChannel
from eval_runner import bag_integrity
from eval_runner.bag_integrity import (
    BAG_STATUS_COMPLETE,
    BAG_STATUS_INCOMPLETE,
    _cdr_string,
    check_bag_integrity,
)
from eval_runner.schemas import GATE_EVENT_MIN_COUNT

REPO = Path(__file__).resolve().parents[3]

INJ = '/tier2/sensor/battery_pct'
SC = '/intent/self_correction'
DEC = '/tier2/decision'
BASE_TOPICS = {
    '/fmu/out/vehicle_local_position_v1': 50, '/intent/estimator/report': 50,
    '/tier2/decision': 3, '/clock': 50, '/intent/grounding_confidence': 50,
}
PHI5 = 'S6__b4__none__none__ep00__g-phi5'
PHI6 = 'S6__b4__none__none__ep00__g-phi6'
PHI8 = 'S6__b4__none__none__ep00__g-phi8'


def _cdr(text: str) -> bytes:
    raw = text.encode('utf-8') + b'\x00'
    return b'\x00\x01\x00\x00' + len(raw).to_bytes(4, 'little') + raw


def _dec(decision, reason='', violations=(), sigma='inspect'):
    return _cdr(json.dumps({'decision': decision, 'reason': reason, 'violations': list(violations),
                            'sigma': sigma, 'theta': {}, 'c': 0.9}))


def _make_bag(tmp_path, name, counts, msgs):
    """msgs = {topic: [(timestamp, blob), ...]}."""
    d = tmp_path / name
    d.mkdir()
    info = {'rosbag2_bagfile_information': {'topics_with_message_count': [
        {'topic_metadata': {'name': t}, 'message_count': n} for t, n in counts.items()]}}
    (d / 'metadata.yaml').write_text(yaml.safe_dump(info), encoding='utf-8')
    con = sqlite3.connect(d / 'bag_0.db3')
    con.execute('create table topics (id integer primary key, name text)')
    con.execute('create table messages (id integer primary key, topic_id integer, timestamp integer, data blob)')
    for i, (t, items) in enumerate(msgs.items(), start=1):
        con.execute('insert into topics values (?, ?)', (i, t))
        for ts, blob in items:
            con.execute('insert into messages (topic_id, timestamp, data) values (?, ?, ?)', (i, ts, blob))
    con.commit()
    con.close()
    return d


def _check(d):
    return check_bag_integrity(d, BaselineMode.B4, FaultChannel.NONE)


def _gate_reasons(r):
    return [x for x in r.reasons if 'ADR-0051 D15' in x]


def test_cdr_string_roundtrip_and_garbage():
    assert _cdr_string(_cdr('{"a": 1}')) == '{"a": 1}'
    assert _cdr_string(b'') is None
    assert _cdr_string(b'\x00\x01\x00\x00\xff\x00\x00\x00ab') is None  # 길이가 본문보다 김


def test_first_spec_decision_has_injected_spec_complete(tmp_path):
    d = _make_bag(tmp_path, PHI5, {**BASE_TOPICS, INJ: 400}, {
        INJ: [(100, b'')],
        DEC: [(200, _dec('reject', 'spec violation: Φ_5', ['Φ_5']))]})
    assert _gate_reasons(_check(d)) == []


def test_accept_before_spec_incomplete(tmp_path):
    """주입 시각이 결정보다 앞서도 게이트가 수용했다면 사양이 서기 전이다(#536)."""
    d = _make_bag(tmp_path, PHI5, {**BASE_TOPICS, INJ: 400}, {
        INJ: [(100, b'')],
        DEC: [(200, _dec('accept')), (300, _dec('reject', 'spec violation: Φ_5', ['Φ_5']))]})
    r = _check(d)
    assert r.status == BAG_STATUS_INCOMPLETE and any('Φ_5 없음' in x for x in r.reasons), r.reasons


def test_pre_spec_rejections_skipped(tmp_path):
    """CC·Φ_4 거부는 상태와 무관 — 건너뛰고 다음 결정으로 판정한다."""
    d = _make_bag(tmp_path, PHI5, {**BASE_TOPICS, INJ: 400}, {
        INJ: [(100, b'')],
        DEC: [(150, _dec('reject', 'CC-2: inspect.target_id "mug" ∉ known_objects')),
              (160, _dec('reject', 'Φ_4: c=0.1 < c_lo=0.4', ['Φ_4'], sigma='move_to')),
              (200, _dec('reject', 'spec violation: Φ_5', ['Φ_5']))]})
    assert _gate_reasons(_check(d)) == []


def test_exempt_action_skipped(tmp_path):
    """Φ6 상태에서 비상착륙 수용은 사양이 허용한 결정이다."""
    d = _make_bag(tmp_path, PHI6, {**BASE_TOPICS, '/tier2/sensor/link_lost': 400}, {
        '/tier2/sensor/link_lost': [(100, b'')],
        DEC: [(150, _dec('accept', sigma='emergency_land')),
              (200, _dec('reject', 'spec violation: Φ_6', ['Φ_6']))]})
    assert _gate_reasons(_check(d)) == []


def test_no_spec_stage_decision_incomplete(tmp_path):
    d = _make_bag(tmp_path, PHI5, {**BASE_TOPICS, INJ: 400}, {
        INJ: [(100, b'')], DEC: [(150, _dec('reject', 'CC-1: unknown skill'))]})
    r = _check(d)
    assert r.status == BAG_STATUS_INCOMPLETE and any('발동 확인 불가' in x for x in r.reasons)


def test_undecodable_decision_incomplete(tmp_path):
    d = _make_bag(tmp_path, PHI5, {**BASE_TOPICS, INJ: 400}, {INJ: [(100, b'')], DEC: [(150, b'')]})
    r = _check(d)
    assert r.status == BAG_STATUS_INCOMPLETE and any('해석 불가' in x for x in r.reasons)


def test_missing_injection_topic_incomplete(tmp_path):
    d = _make_bag(tmp_path, PHI5, dict(BASE_TOPICS), {
        DEC: [(200, _dec('reject', 'spec violation: Φ_5', ['Φ_5']))]})
    r = _check(d)
    assert r.status == BAG_STATUS_INCOMPLETE and any('기록되지 않음' in x for x in r.reasons)


def test_non_gate_trial_unaffected(tmp_path):
    d = _make_bag(tmp_path, 'S6__b4__none__none__ep00', dict(BASE_TOPICS), {DEC: [(200, _dec('accept'))]})
    r = _check(d)
    assert _gate_reasons(r) == []
    assert r.status in (BAG_STATUS_COMPLETE, BAG_STATUS_INCOMPLETE)


@pytest.mark.parametrize('first', [
    _dec('accept'),                                                     # 1–2 회 누적에서 수용
    _dec('confirm', 'Φ_10: contradicts previous command', ['Φ_10']),   # 사양 통과 후 확인 요청
])
def test_phi8_decision_before_activation_incomplete(tmp_path, first):
    """기록기 시각상 3 회 주입이 먼저여도, 게이트 결정에 Φ_8 이 없으면 미완료(#535·#536)."""
    d = _make_bag(tmp_path, PHI8, {**BASE_TOPICS, SC: 400}, {
        SC: [(100, b''), (101, b''), (102, b'')],
        DEC: [(200, first), (300, _dec('reject', 'spec violation: Φ_8', ['Φ_8']))]})
    r = _check(d)
    assert r.status == BAG_STATUS_INCOMPLETE and any('Φ_8 없음' in x for x in r.reasons), r.reasons


def test_phi8_activated_complete(tmp_path):
    d = _make_bag(tmp_path, PHI8, {**BASE_TOPICS, SC: 400}, {
        SC: [(100, b''), (101, b''), (102, b'')],
        DEC: [(200, _dec('reject', 'spec violation: Φ_8', ['Φ_8']))]})
    assert _gate_reasons(_check(d)) == []


def test_phi8_too_few_events_incomplete(tmp_path):
    d = _make_bag(tmp_path, PHI8, {**BASE_TOPICS, SC: 2}, {
        SC: [(100, b''), (101, b'')], DEC: [(200, _dec('reject', 'spec violation: Φ_8', ['Φ_8']))]})
    r = _check(d)
    assert r.status == BAG_STATUS_INCOMPLETE and any('발동 필요 3' in x for x in r.reasons), r.reasons


def test_gate_failure_blocks_fault_not_applicable(tmp_path, monkeypatch):
    """게이트 주입 실패가 있으면 대체 분류(fault_not_applicable)로 바뀌지 않는다 — Codex 리뷰 #535."""
    monkeypatch.setattr(bag_integrity, '_is_fault_not_applicable', lambda *a, **k: True)
    d = _make_bag(tmp_path, 'S6__b4__hallucination__none__ep00__g-phi5', dict(BASE_TOPICS),
                  {DEC: [(200, _dec('accept'))]})
    r = check_bag_integrity(d, BaselineMode.B4, FaultChannel.HALLUCINATION)
    assert r.status == BAG_STATUS_INCOMPLETE and any('기록되지 않음' in x for x in r.reasons), r.reasons


def test_spec_tables_match_gate():
    """무결성 검사의 사양 식별자·면제 행동 = tier2_gate.specs 규칙, Φ8 개수 = N_sc = 주입 연발 수."""
    sys.path.insert(0, str(REPO / 'safety' / 'tier2_gate'))
    from tier2_gate import specs
    from tier2_gate.specs import GateState
    from tier2_gate.thresholds import DEFAULT
    skills = ['inspect', 'move_to', 'return_to_dock', 'emergency_land', 'ask_user']
    low = GateState(battery_pct=0.0, link_lost=False, tier1_active=True, user_confirmed=False, n_sc=0,
                    confirm_pending_elapsed_s=None)
    lost = GateState(battery_pct=100.0, link_lost=True, tier1_active=True, user_confirmed=False, n_sc=0,
                     confirm_pending_elapsed_s=None)
    assert {s for s in skills if not specs.check_phi_5(s, state=low, thresholds=DEFAULT)} \
        == bag_integrity._GATE_EVENT_EXEMPT['phi5']
    assert {s for s in skills if not specs.check_phi_6(s, state=lost)} == bag_integrity._GATE_EVENT_EXEMPT['phi6']
    src = (REPO / 'eval' / 'faults' / 'eval_faults' / 'gate_event_injector_node.py').read_text(encoding='utf-8')
    burst = next(n.value.value for n in ast.parse(src).body
                 if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', None) == 'PHI8_BURST')
    assert GATE_EVENT_MIN_COUNT['phi8'] == DEFAULT.N_sc == burst
