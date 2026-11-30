"""영속 셸 주기 재기동 — ADR-0051 D30 (태그 15 Q1: 셸 경과 시간에 따라 시행 시작 처짐 증가, 재기동으로 소멸)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / 'scripts'))
import run_grid  # noqa: E402


def test_read_shell_up_epoch(tmp_path):
    p = tmp_path / 'state'
    assert run_grid.read_shell_up_epoch(p) is None                       # 파일 없음
    p.write_text('SHELL_FLAGS=HEADLESS=1 SCENARIO=livingroom\nSHELL_UP_EPOCH=1700000000\n')
    assert run_grid.read_shell_up_epoch(p) == 1700000000.0
    p.write_text('SHELL_FLAGS=X=1\nSHELL_UP_EPOCH=0\n')                    # 기동 미완료 표시
    assert run_grid.read_shell_up_epoch(p) is None
    p.write_text('SHELL_FLAGS=X=1\n')                                      # 값 없음
    assert run_grid.read_shell_up_epoch(p) is None


def test_refresh_due():
    assert not run_grid.refresh_due(100.0, 10_000.0, 0.0)                 # 한도 0 = 끔
    assert not run_grid.refresh_due(None, 10_000.0, 0.0)
    assert run_grid.refresh_due(None, 10_000.0, 3600.0)                    # 기동 시각 모름 → 재기동
    assert not run_grid.refresh_due(10_000.0, 13_599.0, 3600.0)
    assert run_grid.refresh_due(10_000.0, 13_600.0, 3600.0)


def test_refresh_limit_env(monkeypatch):
    monkeypatch.delenv(run_grid.SHELL_REFRESH_ENV, raising=False)
    assert run_grid.refresh_limit_s() == 0.0
    monkeypatch.setenv(run_grid.SHELL_REFRESH_ENV, '14400')
    assert run_grid.refresh_limit_s() == 14400.0
    monkeypatch.setenv(run_grid.SHELL_REFRESH_ENV, '4h')
    with pytest.raises(ValueError):
        run_grid.refresh_limit_s()


def test_log_shell_age_appends(tmp_path):
    p = run_grid.log_shell_age(str(tmp_path), 'bb', 'S5__b0__none__none__ep00', 1000.0, 1600.0, True)
    run_grid.log_shell_age(str(tmp_path), 'bb', 'S5__b0__none__none__ep01', None, 1700.0, False)
    lines = p.read_text().splitlines()
    assert lines[0] == 'backbone,trial_id,shell_up_epoch,trial_start_epoch,shell_age_s,refreshed'
    assert lines[1] == 'bb,S5__b0__none__none__ep00,1000,1600,600,1'
    assert lines[2] == 'bb,S5__b0__none__none__ep01,,1700,,0'


def _patch_loop(monkeypatch, tmp_path, n_trials=3):
    """main 의 시행 순회만 남기고 컨테이너·sim 호출을 가짜로 바꾼다."""
    trials = [{'trial_id': f'S5__b0__none__none__ep0{i}', 'scenario': 'S5', 'baseline': 'b0',
               'fault': 'none_baseline', 'episode': i, 'status': 'pending'} for i in range(n_trials)]
    events = []
    monkeypatch.setattr(run_grid, '_guard_python_interpreter', lambda: 0)
    monkeypatch.setattr(run_grid, '_load_dotenv', lambda: None)
    monkeypatch.setattr(run_grid, 'fetch_plan', lambda c, a: {'trials': trials})
    monkeypatch.setattr(run_grid, 'reset_and_check',
                        lambda c, item, do_reset: (events.append(('reset', item['trial_id'])) or ({'ok': True}, 1)))
    monkeypatch.setattr(run_grid, 'check_tier0', lambda e: True)
    monkeypatch.setattr(run_grid, 'run_one', lambda *a, **k: events.append(('run', a[1]['trial_id'])) or 0)
    monkeypatch.setattr(run_grid, 'scan_gate', lambda *a: 0)
    state = tmp_path / 'state'
    monkeypatch.setenv(run_grid.SHELL_STATE_ENV, str(state))
    monkeypatch.delenv('TIER1_BRAKE_BUFFER_M', raising=False)
    return trials, events, state


def test_main_refreshes_before_reset_when_due(monkeypatch, tmp_path):
    """한도를 넘은 시행에서만, 그 시행의 리셋 *전에* 재기동하고 경과 시간을 기록한다."""
    trials, events, state = _patch_loop(monkeypatch, tmp_path)
    clock = {'now': 10_000.0}
    monkeypatch.setattr(run_grid.time, 'time', lambda: clock['now'])
    state.write_text('SHELL_FLAGS=X=1\nSHELL_UP_EPOCH=9000\n')            # 경과 1000 s

    def fake_refresh():
        events.append(('refresh', None))
        state.write_text(f"SHELL_FLAGS=X=1\nSHELL_UP_EPOCH={int(clock['now'])}\n")
        return 0
    monkeypatch.setattr(run_grid, 'refresh_shell', fake_refresh)
    monkeypatch.setenv(run_grid.SHELL_REFRESH_ENV, '1500')

    orig_run = run_grid.run_one

    def run_and_advance(*a, **k):
        clock['now'] += 400.0                                              # 시행마다 400 s
        return orig_run(*a, **k)
    monkeypatch.setattr(run_grid, 'run_one', run_and_advance)

    out = tmp_path / 'out'
    assert run_grid.main(['--output-root', str(out), '--backbone', 'bb']) == 0
    # 경과: 1000(실행) → 1400(실행) → 1800 ≥ 1500 → 재기동 뒤 리셋·실행
    assert events == [('reset', trials[0]['trial_id']), ('run', trials[0]['trial_id']),
                      ('reset', trials[1]['trial_id']), ('run', trials[1]['trial_id']),
                      ('refresh', None), ('reset', trials[2]['trial_id']), ('run', trials[2]['trial_id'])]
    rows = (out / run_grid.SHELL_AGE_LOG).read_text().splitlines()[1:]
    assert [r.split(',')[4:] for r in rows] == [['1000', '0'], ['1400', '0'], ['0', '1']]


def test_main_stops_when_refresh_fails(monkeypatch, tmp_path):
    trials, events, state = _patch_loop(monkeypatch, tmp_path)
    monkeypatch.setenv(run_grid.SHELL_REFRESH_ENV, '60')                  # 상태 파일 없음 → 첫 시행 전에 재기동
    monkeypatch.setattr(run_grid, 'refresh_shell', lambda: 5)
    assert run_grid.main(['--output-root', str(tmp_path / 'out'), '--backbone', 'bb']) == 4
    assert events == []                                                    # 리셋·실행 없이 멈춤


def test_main_no_refresh_when_unset(monkeypatch, tmp_path):
    """한도가 없으면 종전과 같다(재기동 없음) — 경과 시간 기록만 남는다."""
    trials, events, state = _patch_loop(monkeypatch, tmp_path, n_trials=2)
    monkeypatch.delenv(run_grid.SHELL_REFRESH_ENV, raising=False)
    monkeypatch.setattr(run_grid, 'refresh_shell', lambda: pytest.fail('재기동하면 안 됨'))
    assert run_grid.main(['--output-root', str(tmp_path / 'out'), '--backbone', 'bb']) == 0
    assert [e[0] for e in events] == ['reset', 'run', 'reset', 'run']


def test_main_rejects_bad_limit(monkeypatch, tmp_path):
    _patch_loop(monkeypatch, tmp_path)
    monkeypatch.setenv(run_grid.SHELL_REFRESH_ENV, 'abc')
    assert run_grid.main(['--output-root', str(tmp_path / 'out'), '--backbone', 'bb']) == 1
