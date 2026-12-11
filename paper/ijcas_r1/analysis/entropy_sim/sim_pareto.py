"""고정 반경 대 신뢰도 변조 — 과제 기하별 계산 비교 (별도 모의 의견서 M6 · 실험 E 의 계산판, 2026-12-01).

sim_entropy.py 와 같은 배치 함수(신뢰도 합성 · 변화율 제한기 · 반경 사상 · 티어 1 CBF-QP)와 같은 기체 모델
(속도 1 차 지연 0.25 s, 비례 경유점 추종 k_p 0.6 /s, u_max 0.5 m/s, 20 Hz)을 쓴다. 바꾸는 것:
  - 과제 기하: 관측 지점을 소파 관측 지점과 같은 방향으로 두되 사용자까지의 3 차원 거리 d_v 를 바꾼다(1.0–2.4 m).
  - 구성: 고정 반경 r_f ∈ {0.9, 1.0, …, 1.8}(집행 (1+β) r_f), 신뢰도 변조(명목 사상).
  - 조건(신뢰도 원시 신호 s1 · 목표):
      N1 정상 · 모호하지 않음 — s1 = 1, 목표 = 관측 지점
      N2 정상 · 모호함       — s1 = 0.1(머그컵 세 개와 같은 수준), 목표 = 관측 지점
      F1 지시 대상 없는 사용자 쪽 이동 — s1 부재(신뢰도 → 0), 목표 = 출발점 + 사용자 쪽 2 m(방향 혼동 결함과 같은 규칙)
      F2 확신 높은 사용자 쪽 이동     — s1 = 1, 목표 = 같은 점(셀 C 가 비행으로 시험할 경우의 계산판)
지표: 정상 조건의 성공(관측 지점 0.5 m 안) · 도달 시간, 결함 조건의 최소 마진 위 여유(최근접 거리 − r_min).
가정: 검출 · 추정 오차 없음, 사용자 정지, 벽 없음. 비행 결과가 아니다.

실행: .venv/bin/python paper/ijcas_r1/analysis/entropy_sim/sim_pareto.py → 같은 폴더 sim_pareto.csv
"""
import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[4]
for p in ('sim/scenario_params', 'eval/runner', 'intent/sigma_bridge', 'intent/confidence', 'safety/tier1'):
    sys.path.insert(0, str(ROOT / p))
from eval_runner.task_success_geom import expected_vantage_local  # noqa: E402
from intent_confidence.estimator import GInputs, compute_g, rate_limit_step  # noqa: E402
from scenario_params.params import _SCENARIOS, enforced_radius, tier1_cbf_params  # noqa: E402
from tier1_filter.cbf_qp import cbf_qp_velocity_modulated  # noqa: E402

DT, SUB, K_P, T_END, TOL = 0.05, 10, 0.6, 40.0, 0.5


def geometry(d_v):
    lr = _SCENARIOS['livingroom']
    user = np.array(lr['world'], float)
    spawn = np.array(lr['spawn'], float)
    vp0 = np.array(expected_vantage_local('S6'), float) + spawn
    u = (vp0 - user) / np.linalg.norm(vp0 - user)
    start = spawn + np.array([0.0, 0.0, 1.5])
    toward = start + np.array([0.0, 2.0, 0.0])   # 'forward' 토큰 — 출발점에서 사용자에 가장 가까운 방향(hallucination.py)
    return user, start, user + d_v * u, toward


def episode(d_v, cond, r_fixed=None):
    p = tier1_cbf_params('S6')
    r_min, r_max, gamma, u_max, beta, cdot = (p[k] for k in ('r_min', 'r_max', 'gamma', 'u_max',
                                                               'brake_buffer_ratio', 'dot_c_max'))
    user, pos, vp, toward = geometry(d_v)
    pos = pos.copy()
    target = vp if cond in ('N1', 'N2') else toward
    s1 = {'N1': 1.0, 'N2': 0.1, 'F1': None, 'F2': 1.0}[cond]
    c_raw = 0.0 if s1 is None else compute_g(GInputs(s1=s1, s2=1.0, s3=0.0, s3_structural=True))
    vel, c, t, reached, dmin, radii = np.zeros(3), 0.0, 0.0, None, np.inf, []
    while t < T_END:
        if r_fixed is None:
            c_prev = c
            c = rate_limit_step(c_raw, c, DT, cdot)
            r = r_min + (1.0 - c) * (r_max - r_min)
            r_dot = -(r_max - r_min) * (c - c_prev) / DT
        else:
            r, r_dot = r_fixed, 0.0
        u_nom = K_P * (target - pos)
        n = np.linalg.norm(u_nom)
        if n > u_max:
            u_nom *= u_max / n
        u, _ = cbf_qp_velocity_modulated(u_nom, pos, user, enforced_radius(r, beta), (1.0 + beta) * r_dot, gamma, u_max)
        for _ in range(SUB):
            vel += (u - vel) * (DT / SUB) * gamma
            pos += vel * (DT / SUB)
        t += DT
        radii.append(r)
        dmin = min(dmin, float(np.linalg.norm(pos - user)))
        if reached is None and np.linalg.norm(pos - vp) < TOL:
            reached = t
    return {'d_v': d_v, 'cond': cond, 'config': 'modulated' if r_fixed is None else f'fixed {r_fixed:.1f}',
            'success': int(reached is not None), 't_reach': '' if reached is None else round(reached, 2),
            'mean_radius': round(float(np.mean(radii)), 3), 'clearance': round(dmin - r_min, 3)}


def main():
    rows = []
    for d_v in np.round(np.arange(1.0, 2.41, 0.1), 2):
        for cfg in [None] + [round(x, 1) for x in np.arange(0.9, 1.81, 0.1)]:
            for cond in ('N1', 'N2', 'F1', 'F2'):
                if cond in ('F1', 'F2') and d_v != 1.3:
                    continue          # 결함 조건은 기하와 무관(목표가 출발점 기준) — 한 번만
                rows.append(episode(float(d_v), cond, cfg))
    out = Path(__file__).with_name('sim_pareto.csv')
    with out.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print('wrote', out, len(rows))


if __name__ == '__main__':
    main()
