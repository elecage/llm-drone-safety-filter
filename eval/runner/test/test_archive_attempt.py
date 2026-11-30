"""이전 시도 보관 (ADR-0051 D9 결정 3) — 재실행·건너뜀 전에 시행 디렉터리를 지우지 않고 `_superseded/` 로 옮긴다."""

from __future__ import annotations

from eval_runner.bag_integrity import rejudge_trial_bag_statuses, scan_trial_bag_statuses
from eval_runner.trial_meta import SUPERSEDED_DIRNAME, archive_previous_attempt

_META = ('scenario: S6\nbaseline: B2\nfault_class: none\nfault_variant: none\nseed: 1\nwall_clock_s: 10.0\n'
         'bag_status: incomplete\nincomplete_reason: timing_anomaly\n')


def _trial(tmp_path, tid='S6__b2__none__none__ep00'):
    d = tmp_path / 'gpt-4o' / tid
    d.mkdir(parents=True)
    (d / 'trial_meta.yaml').write_text(_META, encoding='utf-8')
    (d / 'metadata.yaml').write_text('rosbag2_bagfile_information: {}\n', encoding='utf-8')
    (d / 'bag_0.db3').write_bytes(b'data')
    return d


def test_archive_moves_whole_attempt_and_keeps_contents(tmp_path):
    d = _trial(tmp_path)
    dest = archive_previous_attempt(d)
    assert not d.exists()
    assert dest.parent == tmp_path / SUPERSEDED_DIRNAME / 'gpt-4o'
    assert dest.name.startswith('S6__b2__none__none__ep00__')
    assert (dest / 'bag_0.db3').read_bytes() == b'data'
    assert 'timing_anomaly' in (dest / 'trial_meta.yaml').read_text(encoding='utf-8')  # 미완료 사유도 보존


def test_archive_missing_dir_is_noop(tmp_path):
    assert archive_previous_attempt(tmp_path / 'gpt-4o' / 'nope') is None


def test_repeated_archives_do_not_collide(tmp_path):
    a = archive_previous_attempt(_trial(tmp_path))
    b = archive_previous_attempt(_trial(tmp_path))
    assert a != b and a.exists() and b.exists()


def test_scan_and_rejudge_ignore_archived_attempts(tmp_path):
    """무결성 검사·재판정·재개는 `<run>/<backbone>/*` 만 본다 — 보관본이 시행으로 집계되지 않는다."""
    archive_previous_attempt(_trial(tmp_path))
    scan = scan_trial_bag_statuses(tmp_path, 'gpt-4o')
    assert scan.complete_ids == () and scan.incomplete_ids == ()
    assert rejudge_trial_bag_statuses(tmp_path, 'gpt-4o') == ()
