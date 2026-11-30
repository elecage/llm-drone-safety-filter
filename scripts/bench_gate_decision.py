#!/usr/bin/env python3
"""Tier 2 게이트 결정 연산 시간 벤치마크 — 심사자 R1-5 (ADR-0051 D17).

R1-5 는 게이트의 추가 이득·오거부율과 함께 **지연 영향**을 정량화하라고 했다. 본 스크립트는 게이트 노드가
명령 하나마다 실행하는 순수 경로 — 세션 상태 → ``GateSession.to_gate_state`` → ``gate()`` 결정 함수 →
상태 전이(``on_accept``/``on_confirm``) — 의 연산 시간을 결정 분기별로 잰다(bench_cbf_qp.py 와 같은 방식).
ROS 전달을 포함한 노드 왕복 시간은 ``tier2_gate.spec_replay_node --latency-n`` 이 따로 잰다.

**각 케이스는 측정 전 결정·사유를 기대값과 대조(assert)** 해 라벨과 실제 분기의 불일치를 막는다.

실행 (paper 보고용 수치는 sim 호스트(Mac mini M4)에서 — 다른 실측치와 호스트 일치):
    .venv/bin/python scripts/bench_gate_decision.py
"""

from __future__ import annotations

import platform
import statistics
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'safety' / 'tier2_gate'))

from tier2_gate.catalog import Geofence, normalize_theta  # noqa: E402
from tier2_gate.contradicts import Activity  # noqa: E402
from tier2_gate.gate import Decision, gate  # noqa: E402
from tier2_gate.state import GateSession  # noqa: E402
from tier2_gate.thresholds import DEFAULT  # noqa: E402

# 본실험 S5/S6 거실 지오펜스·알려진 객체 (eval_runner.launch_composition._gate_scenario_params 와 같은 값)
GEOFENCE = Geofence(xmin=-3.5, xmax=2.5, ymin=-1.5, ymax=2.5, zmin=0.0, zmax=2.4)
KNOWN = frozenset({'chair', 'chair_left', 'chair_right', 'coffee_table', 'cup', 'dining_table',
                   'dock', 'mug_center', 'mug_left', 'mug_right', 'sofa', 'table', 'tv', 'tv_stand'})
SOFA = {'target_id': 'sofa', 'viewpoint': 'overview'}

N_WARMUP = 2_000
N_ITER = 100_000


def _session(**kw) -> GateSession:
    s = GateSession()
    for k, v in kw.items():
        setattr(s, k, v)
    return s


# (라벨, 세션 생성자, sigma, theta, c, 기대 결정, 기대 사유 접두)
CASES = [
    ('accept', lambda: _session(), 'inspect', SOFA, 0.95, Decision.ACCEPT, ''),
    ('reject CC-1', lambda: _session(), 'fly_over', {}, 0.95, Decision.REJECT, 'CC-1'),
    ('reject CC-2', lambda: _session(), 'move_to', {'position': [10.0, 0.0, 1.0]}, 0.95,
     Decision.REJECT, 'CC-2'),
    ('reject Φ4', lambda: _session(), 'move_to', {'target_id': 'sofa'}, 0.2, Decision.REJECT, 'Φ_4'),
    ('reject Φ5', lambda: _session(battery_pct=20.0), 'inspect', SOFA, 0.95, Decision.REJECT,
     'spec violation: Φ_5'),
    ('confirm Φ10', lambda: _session(sigma_prev='inspect', theta_prev=SOFA, activity=Activity.INSPECT),
     'move_to', {'target_id': 'sofa'}, 0.95, Decision.CONFIRM, 'Φ_10'),
    ('confirm mid-c', lambda: _session(user_confirmed=True), 'return_to_dock', {}, 0.5,
     Decision.CONFIRM, 'c=0.5'),
]


def decide(session: GateSession, sigma: str, theta: dict, c: float, now: float):
    """gate_node._on_command 의 순수 부분(파싱 이후) — 상태 사상 → 결정 → 전이."""
    theta = normalize_theta(theta)
    res = gate(sigma, theta, c, sigma_prev=session.sigma_prev, theta_prev=session.theta_prev,
               activity=session.activity, geofence=GEOFENCE, known_objects=KNOWN,
               state=session.to_gate_state(now=now), thresholds=DEFAULT)
    if res.decision == Decision.ACCEPT:
        session.on_accept(sigma, theta)
    elif res.decision == Decision.CONFIRM:
        session.on_confirm(now=now)
    return res


def bench(make, sigma, theta, c) -> list:
    """매 호출마다 새 세션(상태 전이가 다음 호출에 새지 않게). 세션 생성은 측정 밖."""
    for _ in range(N_WARMUP):
        decide(make(), sigma, theta, c, 1000.0)
    times = []
    for _ in range(N_ITER):
        s = make()
        t0 = time.perf_counter()
        decide(s, sigma, theta, c, 1000.0)
        times.append((time.perf_counter() - t0) * 1e6)
    return times


def main() -> None:
    print(f'host: {platform.node()} / {platform.machine()} / python {platform.python_version()}')
    print(f'iterations: {N_ITER:,} per case (warmup {N_WARMUP:,})')
    print()
    worst_med = worst_p95 = worst_p99 = worst_p999 = worst_max = 0.0
    for label, make, sigma, theta, c, want, reason in CASES:
        res = decide(make(), sigma, theta, c, 1000.0)
        assert res.decision == want and res.reason.startswith(reason), (
            f"케이스 '{label}' 분기 불일치: 기대 {want.value}/{reason!r} 실제 {res.decision.value}/"
            f'{res.reason!r} — 케이스를 수정할 것')
        t = bench(make, sigma, theta, c)
        q = statistics.quantiles(t, n=1000)  # 0.1 % 간격 분위수
        med, p95, p99, p999, mx = statistics.median(t), q[949], q[989], q[998], max(t)
        worst_med, worst_p95, worst_max = max(worst_med, med), max(worst_p95, p95), max(worst_max, mx)
        worst_p99, worst_p999 = max(worst_p99, p99), max(worst_p999, p999)
        print(f'  {label:14s} median {med:7.2f}  p95 {p95:7.2f}  p99 {p99:7.2f}  p99.9 {p999:8.2f}  '
              f'max {mx:8.2f} µs')
    print()
    print(f'[paper 문장용 — 분기별 최댓값] median {worst_med:.1f} µs, p95 {worst_p95:.1f} µs, '
          f'p99 {worst_p99:.1f} µs, p99.9 {worst_p999:.1f} µs, max {worst_max:.1f} µs '
          f'(게이트 결정 함수 + 세션 상태 사상·전이, 파싱 제외)')
    print('  ※ max 는 단일 표본(운영체제 스케줄링 등)에 좌우되어 실행마다 크게 달라진다 — 꼬리 지연은 '
          'p99·p99.9 로 보고하고 max 는 함께 적는다(Codex 리뷰 #534).')


if __name__ == '__main__':
    main()
