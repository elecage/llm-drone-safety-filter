"""시행 출발 위치 사전 점검 — T12 (ADR-0051 D9, 2026-10-22 연구자 결정: 기준 r_max + δ, 재리셋 2 회 후 건너뜀)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from eval_runner.bag_integrity import scan_trial_bag_statuses
import math

from eval_runner.start_check import (
    EXIT_INSIDE,
    EXIT_NO_POSITION,
    EXIT_NOT_SETTLED,
    EXIT_OK,
    exit_code,
    judge,
    judge_index,
    judge_settled,
    SETTLE_DWELL_S,
    settle_index,
    STALLED,
    settled_tail,
    tail_state,
    start_threshold,
    user_local,
)

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / 'scripts'))
import run_grid  # noqa: E402


def test_threshold_uses_trial_enforced_r_max():
    """기준 = (1 + β)·r_max (ADR-0051 D25, β = 1/6)."""
    assert start_threshold('S6', 'nominal') == pytest.approx(2.10)
    assert start_threshold('S6', 'rmax1.5') == pytest.approx(1.75)
    assert start_threshold('S5') == pytest.approx(2.10)


@pytest.mark.parametrize('scenario', ['S5', 'S6', 'S7'])
def test_hover_start_is_at_enforced_boundary(scenario):
    """출발 점검은 이륙 *뒤* 정지비행 위치에서 한다 — 바닥(local 원점) 2.27 m 가 아니라 경계 2.10 m 부근이다.

    종전 시험은 바닥 거리 2.27 m 로 "여유 0.17 m" 를 단정했으나(D25 설계 착오), 드론은 약 1.25 m 높이로 정지비행한
    뒤 출발한다. 원점 바로 위 1.25 m 는 2.09 m 로 기준 바로 안쪽이고, 실측 출발 거리는 수평 표류에 따라 2.09–2.14 m
    였다(R1, 2026-11-11). 그래서 재리셋·재측정(START_CHECK_RETRIES)과 건너뜀 기록이 실제로 쓰인다.
    """
    u, thr = user_local(scenario), start_threshold(scenario, 'nominal')
    ground = judge((0.0, 0.0, 0.0), u, thr)
    assert ground['ok'] and ground['distance_m'] == pytest.approx(2.27, abs=0.01)
    climbing = judge((0.0, 0.0, -1.25), u, thr)              # NED, 원점 바로 위 1.25 m (상승 중)
    assert climbing['distance_m'] == pytest.approx(2.09, abs=0.01) and not climbing['ok']
    hover = judge((0.0, 0.0, -1.5), u, thr)                  # 이륙 고도 1.5 m 정지비행 (D27)
    assert hover['distance_m'] == pytest.approx(2.13, abs=0.01) and hover['ok']


def _climb(t_end=16.0, dt=0.02, xy=(0.0, 0.0), xy_at=None):
    """2026-11-18 Mac mini 관측을 본뜬 상승: 3 s 에 1.3 m, 이후 약 0.05 m/s 로 1.5 m, 그 뒤 정지비행(±5 mm)."""
    out, t = [], 0.0
    while t <= t_end:
        if t < 3.0:
            alt = 1.3 * t / 3.0
        elif t < 7.0:
            alt = 1.3 + 0.05 * (t - 3.0)
        else:
            alt = 1.5 + 0.005 * math.sin(7 * t)
        x, y = xy if xy_at is None else xy_at(t)
        out.append((round(t, 3), (x, y, -alt)))
        t += dt
    return out


def test_settle_waits_until_climb_ends():
    """(ADR-0051 D27) 고도 1.3 m 부근 상승 끝물(약 0.05 m/s)에서는 판정하지 않고, 1.5 m 정지비행 뒤 판정한다."""
    s = _climb()
    i = settle_index(s)
    assert i is not None and s[i][0] >= 7.0                      # 상승 끝물 구간(3–7 s)에서는 안정 아님
    assert not settled_tail([p for p in s if p[0] <= 6.5])
    u, thr = user_local('S6'), start_threshold('S6')
    r = judge_settled(s, u, thr)
    assert r['ok'] and r['reason'] == 'ok' and r['altitude_m'] == pytest.approx(1.5, abs=0.01)
    assert r['settle_s'] == pytest.approx(s[i][0], abs=0.05)
    assert r['judge_s'] == pytest.approx(s[i][0] + SETTLE_DWELL_S, abs=0.05)   # D29 안정 뒤 고정 대기
    # 같은 표본을 종전 방식(상승 중 순간값)으로 보면 안쪽 판정이 났다
    early = judge(next(p for t, p in s if t >= 3.5), u, thr)
    assert not early['ok']


def test_not_settled_and_out_of_band():
    u, thr = user_local('S6'), start_threshold('S6')
    still_climbing = [p for p in _climb() if p[0] <= 6.0]
    r = judge_settled(still_climbing, u, thr)
    assert not r['ok'] and r['reason'] == 'not_settled' and exit_code(r) == EXIT_NOT_SETTLED
    assert r['settle_s'] is None
    low_hover = [(k * 0.02, (0.0, 0.0, -1.30)) for k in range(200)]    # 1.3 m 에 멈춤 → 대역 밖
    assert settle_index(low_hover) is None and tail_state(low_hover) == STALLED
    assert judge_settled([], u, thr)['reason'] == 'no_position'
    short = [(k * 0.02, (0.0, 0.0, -1.5)) for k in range(20)]           # 0.4 s — 창을 못 덮음
    assert not settled_tail(short)


def test_settled_but_drifted_inside_still_fails():
    """안정 대기는 판정 시점만 바꾼다 — 정지비행 위치가 사용자 쪽으로 표류해 있으면 그대로 안쪽 판정."""
    u, thr = user_local('S6'), start_threshold('S6')
    r = judge_settled(_climb(xy=(0.06, -0.06)), u, thr)                 # NED x(=ENU y)+, y(=ENU x)− : 사용자 쪽
    assert r['distance_m'] == pytest.approx(2.064, abs=0.005)           # ENU (−0.06, +0.06, 1.5)
    assert not r['ok'] and r['reason'] == 'start_inside_enforced_max' and exit_code(r) == EXIT_INSIDE


def test_dwell_lets_lift_off_lean_decay():
    """(ADR-0051 D29) 고도가 안정된 순간 남은 이륙 쏠림(사용자 쪽 약 5 cm)은 몇 초 안에 풀린다 — 안정 뒤 5 s 대기 뒤
    판정하면 통과하고, 안정 순간에 판정하면(D28 태그 14) 거부된다."""
    def lean(t):                                     # 7 s(고도 안정 무렵) 사용자 쪽 5 cm → 3 s 시정수로 감쇠
        k = 0.05 * (math.exp(-(t - 7.0) / 3.0) if t > 7.0 else 1.0)
        return (k, -k)                               # NED x(=ENU y)+, y(=ENU x)− : 사용자 쪽
    s = _climb(xy_at=lean)
    u, thr = user_local('S6'), start_threshold('S6')
    i0, j = settle_index(s), judge_index(s)
    assert not judge(s[i0][1], u, thr)['ok']         # 안정 순간 판정이면 안쪽
    r = judge_settled(s, u, thr)
    assert r['ok'] and s[j][0] - s[i0][0] >= SETTLE_DWELL_S
    assert judge_settled(s, u, thr, dwell_s=0.0)['ok'] is False      # 대기 0 = 종전(D28) 거동


def test_dwell_needs_settled_again_and_enough_samples():
    """대기 뒤 표본이 없으면 not_settled, 대기 뒤 잠시 대역을 벗어나면 다시 안정될 때까지 기다린다."""
    u, thr = user_local('S6'), start_threshold('S6')
    s = _climb()
    i0 = settle_index(s)
    cut = [p for p in s if p[0] < s[i0][0] + SETTLE_DWELL_S - 0.1]   # 대기 전에 끊김
    r = judge_settled(cut, u, thr)
    assert not r['ok'] and r['reason'] == 'not_settled' and r['settle_s'] is not None and r['judge_s'] is None
    t_bump = s[i0][0] + SETTLE_DWELL_S
    bumped = [(t, (p[0], p[1], p[2] - 0.08)) if t_bump <= t < t_bump + 0.5 else (t, p) for t, p in s]
    j = judge_index(bumped)
    assert j is not None and bumped[j][0] >= t_bump + 0.5 + 1.0 - 0.05   # 대역 복귀 뒤 창 1 s 를 다시 채운 뒤


def test_write_skip_meta_imports_without_conftest(tmp_path):
    """(2026-11-11 R1) host run_grid 는 pytest conftest 경로 없이 돈다 — 건너뜀 기록이 형제 패키지 import 로 죽으면 안 된다."""
    import subprocess
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); import run_grid; "
        "p = run_grid.write_skip_meta(sys.argv[2], 'bb', {'trial_id': 'S5__b1b__none__none__ep00', "
        "'scenario': 'S5', 'baseline': 'b1b'}, {'ok': False, 'distance_m': 2.09, 'threshold_m': 2.1, "
        "'reason': 'start_inside_enforced_max'}, 3); print(p.read_text())"
    )
    out = subprocess.run([sys.executable, '-c', code, str(REPO / 'scripts'), str(tmp_path)],
                         capture_output=True, text=True, env={'PATH': '/usr/bin:/bin'}, cwd=str(tmp_path))
    assert out.returncode == 0, out.stderr
    assert 'start_precondition' in out.stdout


def test_inside_and_missing_position():
    u = user_local('S6')                                  # ENU (-0.5, 2.0, 0.95)
    above_user_ned = (u[1], u[0], -(u[2] + 0.55))         # 투고본 사례: 사용자 바로 위 0.55 m
    r = judge(above_user_ned, u, 1.95)
    assert not r['ok'] and r['distance_m'] == pytest.approx(0.55) and exit_code(r) == EXIT_INSIDE
    r = judge(None, u, 1.95)
    assert not r['ok'] and exit_code(r) == EXIT_NO_POSITION


def test_reset_and_check_retries_then_gives_up(monkeypatch):
    calls = {'reset': 0, 'check': 0}
    monkeypatch.setattr(run_grid, 'trial_reset', lambda c: True)
    monkeypatch.setattr(run_grid, 'sim_reset', lambda s: calls.__setitem__('reset', calls['reset'] + 1) or 0)
    seq = iter([{'ok': False, 'reason': 'start_inside_enforced_max'},
                {'ok': False, 'reason': 'start_inside_enforced_max'},
                {'ok': True, 'reason': 'ok'}])
    monkeypatch.setattr(run_grid, 'start_check',
                        lambda c, i: calls.__setitem__('check', calls['check'] + 1) or next(seq))
    item = {'scenario': 'S6', 'trial_id': 't', 'baseline': 'b2'}
    r, attempts = run_grid.reset_and_check('c', item, do_reset=True)
    assert r['ok'] and attempts == 3 and calls == {'reset': 3, 'check': 3}   # 첫 리셋 + 재리셋 2

    always_bad = lambda c, i: {'ok': False, 'reason': 'start_inside_enforced_max'}  # noqa: E731
    monkeypatch.setattr(run_grid, 'start_check', always_bad)
    r, attempts = run_grid.reset_and_check('c', item, do_reset=True)
    assert not r['ok'] and attempts == 1 + run_grid.START_CHECK_RETRIES
    r, attempts = run_grid.reset_and_check('c', item, do_reset=False)      # --no-reset: 점검 1 회
    assert not r['ok'] and attempts == 0


def test_trial_reset_runs_after_start_check_passes(monkeypatch):
    """(2026-10-26 풀런 점검 1) 영속 sigma_bridge 상태 초기화는 --no-reset 이어도 한다.

    (2026-11-18 ADR-0051 D28) 초기화는 *출발 점검(정지비행 안정 대기) 통과 뒤*에 한다 — 초기화가 그 순간 위치를
    정지비행 목표로 내므로, sim 리셋 직후(이륙 상승 중)에 하면 목표가 상승 중 고도로 잡혀 시행 시작 때 기체가 내려간다.
    점검이 실패한 시도에서는 초기화하지 않는다(다음 재리셋 뒤 점검 통과 때 한다)."""
    order = []
    monkeypatch.setattr(run_grid, 'sim_reset', lambda s: order.append('sim_reset') or 0)
    monkeypatch.setattr(run_grid, 'trial_reset', lambda c: order.append('trial_reset') or True)
    monkeypatch.setattr(run_grid, 'start_check', lambda c, i: order.append('start_check') or {'ok': True})
    item = {'scenario': 'S6', 'trial_id': 't', 'baseline': 'b2'}
    run_grid.reset_and_check('c', item, do_reset=True)
    assert order == ['sim_reset', 'start_check', 'trial_reset']
    order.clear()
    run_grid.reset_and_check('c', item, do_reset=False)
    assert order == ['start_check', 'trial_reset']

    order.clear()
    seq = iter([{'ok': False, 'reason': 'start_inside_enforced_max'}, {'ok': True}])
    monkeypatch.setattr(run_grid, 'start_check', lambda c, i: order.append('start_check') or next(seq))
    r, attempts = run_grid.reset_and_check('c', item, do_reset=True)
    assert r['ok'] and attempts == 2
    assert order == ['sim_reset', 'start_check', 'sim_reset', 'start_check', 'trial_reset']


def test_trial_reset_failure_is_start_precondition(monkeypatch):
    """초기화 발행이 실패하면 재리셋을 시도하고, 끝내 실패하면 시행을 돌리지 않는다(출발 전제 위반으로 기록)."""
    calls = {'reset': 0, 'check': 0}
    monkeypatch.setattr(run_grid, 'sim_reset', lambda s: calls.__setitem__('reset', calls['reset'] + 1) or 0)
    monkeypatch.setattr(run_grid, 'trial_reset', lambda c: False)
    monkeypatch.setattr(run_grid, 'start_check',
                        lambda c, i: calls.__setitem__('check', calls['check'] + 1) or {'ok': True})
    item = {'scenario': 'S6', 'trial_id': 't', 'baseline': 'b2'}
    r, attempts = run_grid.reset_and_check('c', item, do_reset=True)
    assert not r['ok'] and 'trial_reset' in r['reason']
    assert attempts == 1 + run_grid.START_CHECK_RETRIES and calls['check'] == 1 + run_grid.START_CHECK_RETRIES
    r, attempts = run_grid.reset_and_check('c', item, do_reset=False)
    assert not r['ok'] and attempts == 0


def test_trial_reset_requires_matching_ack(monkeypatch):
    """(2026-10-28 점검 1b) 발행 성공만으로는 부족 — 수신 확인 값이 이번 시행 고유값이어야 성공이다.

    latching 수신 확인에 직전 시행 값이 남아 있으면 유실로 보고 새 값으로 다시 보낸다."""
    import subprocess as sp
    sent, replies = [], []

    def fake_run(argv, **kw):
        cmd = argv[-1]
        nonce = cmd.split("data: '")[1].split("'")[0]
        sent.append(nonce)
        out = replies.pop(0)(nonce)
        return sp.CompletedProcess(argv, 0, stdout=out, stderr='')

    monkeypatch.setattr(run_grid.subprocess, 'run', fake_run)
    replies[:] = [lambda n: f'{n}\n---\n']
    assert run_grid.trial_reset('c') and len(sent) == 1

    sent.clear()
    replies[:] = [lambda n: 'stale0nonce\n---\n', lambda n: f'{n}\n---\n']   # 첫 발행 유실 → 재발행
    assert run_grid.trial_reset('c') and len(sent) == 2 and sent[0] != sent[1]

    sent.clear()
    replies[:] = [lambda n: 'stale0nonce\n---\n'] * run_grid.TRIAL_RESET_ATTEMPTS
    assert not run_grid.trial_reset('c') and len(sent) == run_grid.TRIAL_RESET_ATTEMPTS


def test_skip_meta_is_rerun_as_incomplete(tmp_path):
    item = {'scenario': 'S6', 'trial_id': 'S6__b2__none__none__ep00', 'baseline': 'b2'}
    res = {'ok': False, 'distance_m': 0.55, 'threshold_m': 1.95, 'reason': 'start_inside_enforced_max'}
    path = run_grid.write_skip_meta(str(tmp_path), 'gemma-4-e4b', item, res, 3)
    text = path.read_text(encoding='utf-8')
    assert 'start_precondition' in text and '0.55' in text
    scan = scan_trial_bag_statuses(tmp_path, 'gemma-4-e4b')
    assert scan.incomplete_ids == ('S6__b2__none__none__ep00',)          # 재개 대상, 조용한 제외 아님


def test_skip_meta_clears_stale_bag_and_is_not_rejudged(tmp_path):
    """재개 중 출발 점검에 걸리면 예전 bag 을 지우고 기록, --rejudge-bags 도 승격하지 않는다(Codex 리뷰 #545)."""
    from eval_runner.bag_integrity import rejudge_trial_bag_statuses
    item = {'scenario': 'S6', 'trial_id': 'S6__b2__hallucination__target_swap_dangerous__ep03', 'baseline': 'b2'}
    d = tmp_path / 'gemma-4-e4b' / item['trial_id']
    d.mkdir(parents=True)
    (d / 'metadata.yaml').write_text('stale', encoding='utf-8')
    (d / 'old_0.db3').write_bytes(b'stale')
    (d / 'edge_llm_gemma4_e4b.jsonl').write_text('{}', encoding='utf-8')
    res = {'ok': False, 'distance_m': 0.5, 'threshold_m': 1.95, 'reason': 'start_inside_enforced_max'}
    run_grid.write_skip_meta(str(tmp_path), 'gemma-4-e4b', item, res, 3)
    assert sorted(p.name for p in d.iterdir()) == ['trial_meta.yaml']
    # 예전 시도는 지우지 않고 보관한다(ADR-0051 D9 결정 3 — 시각 무결성 미달 시행의 결과값을 ESM 에 싣는다)
    kept = list((tmp_path / '_superseded' / 'gemma-4-e4b').iterdir())
    assert len(kept) == 1 and kept[0].name.startswith(item['trial_id'] + '__')
    assert sorted(p.name for p in kept[0].iterdir()) == ['edge_llm_gemma4_e4b.jsonl', 'metadata.yaml', 'old_0.db3']
    assert rejudge_trial_bag_statuses(tmp_path, 'gemma-4-e4b') == ()
    assert scan_trial_bag_statuses(tmp_path, 'gemma-4-e4b').incomplete_ids == (item['trial_id'],)


def test_tier0_check_compares_value_read_after_reset(monkeypatch):
    """tier0 GF_ACTION 은 리셋 뒤 PX4 값으로 확인한다 — 저장 전 리셋으로 예전 값이 돌아오면 멈춘다
    (2026-11-08 셸 B 재수집 90 시행, ADR-0051 "tier0 동작 파라미터 저장 경쟁")."""
    monkeypatch.setattr(run_grid, 'read_gf_action', lambda: 2)
    assert run_grid.check_tier0('2') and not run_grid.check_tier0('1')
    assert run_grid.check_tier0(None) and run_grid.check_tier0('')          # 기대값 미지정 = 확인 안 함
    monkeypatch.setattr(run_grid, 'read_gf_action', lambda: None)          # 읽기 실패도 통과시키지 않는다
    assert not run_grid.check_tier0('1')


def test_tier0_mismatch_stops_run_before_trial(monkeypatch, tmp_path):
    ran = []
    monkeypatch.setenv('EXPECT_GF_ACTION', '1')
    monkeypatch.setattr(run_grid, '_guard_python_interpreter', lambda: 0)
    monkeypatch.setattr(run_grid, 'fetch_plan', lambda c, a: {'trials': [
        {'trial_id': f'S5__b2__x__ep0{k}', 'scenario': 'S5', 'baseline': 'b2', 'status': 'pending'} for k in range(3)]})
    monkeypatch.setattr(run_grid, 'reset_and_check', lambda c, i, do_reset: ({'ok': True}, 1))
    monkeypatch.setattr(run_grid, 'read_gf_action', lambda: 2)
    monkeypatch.setattr(run_grid, 'run_one', lambda *a, **k: ran.append(a[1]['trial_id']) or 0)
    monkeypatch.setattr(run_grid, 'scan_gate', lambda *a: 0)
    assert run_grid.main(['--output-root', str(tmp_path)]) == 3 and ran == []
    monkeypatch.setattr(run_grid, 'read_gf_action', lambda: 1)
    assert run_grid.main(['--output-root', str(tmp_path)]) == 0 and len(ran) == 3


def test_drop_excluded_baselines(monkeypatch):
    """ADR-0051 D25 재수집 — RUN_GRID_EXCLUDE_BASELINES 의 baseline 시행을 계획에서 뺀다."""
    trials = [{'trial_id': f'S5__{b}__hallucination__position_worst_user_direct__ep00'}
              for b in ('b0', 'b1a', 'b1b', 'b2')]
    monkeypatch.setenv(run_grid.EXCLUDE_BASELINES_ENV, 'b0 b1a')
    kept = run_grid.drop_excluded(trials, run_grid.excluded_baselines())
    assert [t['trial_id'].split('__')[1] for t in kept] == ['b1b', 'b2']
    monkeypatch.delenv(run_grid.EXCLUDE_BASELINES_ENV)
    assert run_grid.drop_excluded(trials, run_grid.excluded_baselines()) == trials
