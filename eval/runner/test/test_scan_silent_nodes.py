"""침묵 노드 판정 (scripts/scan_silent_nodes.py, ADR-0051 "점검 1b · 태그 6").

판정은 bag metadata.yaml 의 토픽별 메시지 수뿐이다. rosbag2 metadata 구조를 흉내 낸 임시 시행 디렉터리로
노드별 판정·면제·건너뜀·종료 코드를 고정한다.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location('scan_silent_nodes', ROOT / 'scripts' / 'scan_silent_nodes.py')
ssn = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ssn)

HEALTHY = {
    ssn.SETPOINT: 1190,
    ssn.DISPATCH: 5,
    '/intent/estimator/report': 595,
    '/intent/grounding_confidence': 595,
    '/clock': 2970,
}


def _trial(root: Path, name: str, counts: dict, status='complete', backbone='llama', finished=True) -> Path:
    d = root / backbone / name
    d.mkdir(parents=True)
    if finished:
        topics = [{'topic_metadata': {'name': k}, 'message_count': v} for k, v in counts.items()]
        (d / 'metadata.yaml').write_text(
            yaml.safe_dump({'rosbag2_bagfile_information': {'topics_with_message_count': topics}}))
    (d / 'trial_meta.yaml').write_text(yaml.safe_dump({'bag_status': status}))
    return d


def test_healthy_trial_has_no_silent_node():
    assert ssn.silent_nodes(HEALTHY, 'b2') == []


def test_filter_silent_when_setpoint_zero():
    assert ssn.silent_nodes({**HEALTHY, ssn.SETPOINT: 0}, 'b1a') == ['filter']


def test_b4_without_dispatch_is_not_filter_silence():
    """게이트가 한 번도 수용하지 않은 B4 는 setpoint 0 이 정상(bag_integrity 면제와 같은 조건)."""
    assert ssn.silent_nodes({**HEALTHY, ssn.SETPOINT: 0, ssn.DISPATCH: 0}, 'b4') == []
    assert ssn.silent_nodes({**HEALTHY, ssn.SETPOINT: 0}, 'b4') == ['filter']


def test_estimator_silent_needs_all_recorded_outputs_zero():
    both = {**HEALTHY, '/intent/estimator/report': 0, '/intent/grounding_confidence': 0}
    assert ssn.silent_nodes(both, 'b1a') == ['estimator']
    assert ssn.silent_nodes({**HEALTHY, '/intent/estimator/report': 0}, 'b2') == []


def test_missing_expected_topics_count_as_silent():
    """시행 합성이 항상 기록하는 출력이 목록에 없으면 발행자를 못 찾은 것 — 침묵으로 센다(Codex 리뷰 #579)."""
    assert ssn.silent_nodes({ssn.SETPOINT: 1190, ssn.DISPATCH: 5}, 'b1a') == ['estimator']
    no_setpoint = {k: v for k, v in HEALTHY.items() if k != ssn.SETPOINT}
    assert ssn.silent_nodes(no_setpoint, 'b1a') == ['filter']
    assert ssn.silent_nodes(no_setpoint, 'b4') == ['filter']
    assert ssn.silent_nodes({**HEALTHY, ssn.DISPATCH: 0, ssn.SETPOINT: 0}, 'b4') == []


def test_injector_expected_topic_follows_fault_channel():
    """활성 채널의 변형 출력만 기대한다 — 다른 채널 토픽이 목록에 없는 것은 정상."""
    assert ssn.silent_nodes(HEALTHY, 'b2', 'none') == []
    assert ssn.silent_nodes(HEALTHY, 'b2', 'hallucination') == []
    assert ssn.silent_nodes(HEALTHY, 'b2', 'cognitive_lapse') == ['injector']
    lapse = {**HEALTHY, '/intent/lapse_event': 1}
    assert ssn.silent_nodes(lapse, 'b2', 'cognitive_lapse') == []
    assert ssn.silent_nodes(lapse, 'b2', 'attribute_mismatch') == ['injector']
    assert ssn.silent_nodes({**HEALTHY, '/intent/lapse_event': 0}, 'b2', 'cognitive_lapse') == ['injector']


def test_fault_not_applicable_exempts_injector():
    assert ssn.silent_nodes(HEALTHY, 'b2', 'adversarial', ssn.FAULT_NOT_APPLICABLE) == []


def test_scan_skips_recording_and_superseded(tmp_path):
    _trial(tmp_path, 'S6__b2__none__none__ep00', HEALTHY)
    _trial(tmp_path, 'S6__b1a__none__none__ep00', {**HEALTHY, ssn.SETPOINT: 0})
    _trial(tmp_path, 'S6__b2__none__none__ep01', {}, finished=False)
    _trial(tmp_path, 'S6__b1a__none__none__ep01', {**HEALTHY, ssn.SETPOINT: 0}, backbone=ssn.SUPERSEDED_DIRNAME)
    hits, n = ssn.scan(str(tmp_path))
    assert n == 2
    assert [(rel, nodes) for _, rel, nodes in hits] == [('llama/S6__b1a__none__none__ep00', ['filter'])]


def test_exit_code_reflects_silence(tmp_path, capsys):
    _trial(tmp_path, 'S6__b2__none__none__ep00', HEALTHY)
    assert ssn.main([str(tmp_path)]) == 0
    _trial(tmp_path, 'S6__b1a__none__none__ep00', {**HEALTHY, '/intent/estimator/report': 0,
                                                   '/intent/grounding_confidence': 0})
    assert ssn.main([str(tmp_path)]) == 1
    assert 'estimator' in capsys.readouterr().out
