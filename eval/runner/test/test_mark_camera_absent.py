"""카메라 입력 전무 시행 표시 (scripts/mark_camera_absent.py, ADR-0051 "점검 1 · 태그 6").

판정은 신뢰도 추정기 보고의 s1_reason 이 시행 내내 stale 인지뿐이다. rosbag2 sqlite 구조(topics·messages)를
흉내 낸 임시 시행 디렉터리로 표시 대상·건너뜀·보기 전용을 고정한다.
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import struct
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location('mark_camera_absent', ROOT / 'scripts' / 'mark_camera_absent.py')
mca = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mca)


def _cdr(s: str) -> bytes:
    b = s.encode('utf-8') + b'\0'
    return b'\x00\x01\x00\x00' + struct.pack('<I', len(b)) + b


def _trial(root: Path, backbone: str, name: str, reasons, status='complete', finished=True) -> Path:
    d = root / backbone / name
    d.mkdir(parents=True)
    con = sqlite3.connect(d / f'{name}_0.db3')
    con.execute('create table topics (id integer, name text)')
    con.execute('create table messages (id integer, topic_id integer, timestamp integer, data blob)')
    con.execute('insert into topics values (1, ?)', (mca.REPORT_TOPIC,))
    con.execute('insert into topics values (2, ?)', ('/clock',))
    for i, r in enumerate(reasons):
        con.execute('insert into messages values (?, 1, ?, ?)', (i, i * 100, _cdr(json.dumps({'s1_reason': r}))))
    con.execute('insert into messages values (999, 2, 5, ?)', (b'x',))
    con.commit()
    con.close()
    if finished:
        (d / 'metadata.yaml').write_text('rosbag2_bagfile_information: {}\n')
    (d / 'trial_meta.yaml').write_text(yaml.safe_dump({'bag_status': status, 'trial_id': name}))
    return d


def _meta(d: Path) -> dict:
    return yaml.safe_load((d / 'trial_meta.yaml').read_text())


def test_string_cdr_roundtrip():
    assert mca.string_cdr(_cdr('{"s1_reason": "stale"}')) == '{"s1_reason": "stale"}'


def test_verdict():
    assert mca.camera_absent([]) is None
    assert mca.camera_absent(['stale'] * 5) is True
    # 성공 시행처럼 처음 몇 보고만 stale 이고 뒤에 검출이 오면 입력 있음
    assert mca.camera_absent(['stale', 'stale', 'no_referent', 'latched']) is False


def test_marked_meta_keeps_other_keys():
    raw = {'bag_status': 'complete', 'trial_id': 't', 'seed': 3}
    out = mca.marked_meta(raw)
    assert out['bag_status'] == 'incomplete'
    assert out['incomplete_reason'] == 'camera_input_absent'
    assert out['seed'] == 3 and out['trial_id'] == 't'
    # 추가 키는 메타데이터 로더 허용 키 안이어야 추출기·제외 시행 표가 읽는다 (Codex 리뷰 #578)
    from eval_metrics.trial_meta import _OPTIONAL_KEYS
    assert set(out) - set(raw) <= _OPTIONAL_KEYS


def test_scan_marks_only_complete_absent(tmp_path):
    dead = _trial(tmp_path, 'gemma', 'S6__b2__none__none__ep08', ['stale'] * 6)
    live = _trial(tmp_path, 'gemma', 'S6__b2__none__none__ep07', ['stale', 'no_match', 'latched'])
    writing = _trial(tmp_path, 'gemma', 'S6__b3__none__none__ep00', ['stale'] * 6, finished=False)
    already = _trial(tmp_path, 'gemma', 'S6__b4__none__none__ep00', ['stale'] * 6, status='incomplete')
    noreport = _trial(tmp_path, 'llama', 'S5__b2__none__none__ep00', [])
    archived = _trial(tmp_path, '_superseded', 'S6__b1a__none__none__ep00__20261102T000000000000Z', ['stale'] * 6)

    hits, n_scanned, n_noreport = mca.scan(str(tmp_path), apply=False)
    assert hits == [str(dead)]
    assert (n_scanned, n_noreport) == (3, 1)
    assert _meta(dead)['bag_status'] == 'complete'  # 보기 전용은 바꾸지 않는다

    hits, _, _ = mca.scan(str(tmp_path), apply=True)
    assert hits == [str(dead)]
    assert _meta(dead)['incomplete_reason'] == 'camera_input_absent'
    assert json.loads((dead / mca.CHECK_FILE).read_text()) == {
        'reason': 'camera_input_absent', 'n_reports': 6, 'n_live': 0}
    assert not (live / mca.CHECK_FILE).exists()
    for d in (live, writing, noreport, archived):
        assert _meta(d)['bag_status'] == 'complete'
    assert _meta(already) == {'bag_status': 'incomplete', 'trial_id': already.name}

    # 표시 뒤 다시 돌리면 대상 없음 (재실행 전 반복 실행 안전)
    assert mca.scan(str(tmp_path), apply=True)[0] == []
