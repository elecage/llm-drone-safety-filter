"""중간 지시 후보 엔트로피 계산 시뮬레이션 (모의 재심사 4 회차 P5, 2026-12-01 연구자 "엔트로피 중간값을 모의했을 때 결과 도출").

비행 없이, 배치 코드의 순수 함수를 그대로 써서 소파 장면 관측 과제를 계산한다.
  - 신뢰도 합성: intent_confidence.estimator.compute_g (c = s1·s2·s3, 로컬 모델은 s3 구조적 제외)
  - 변화율 제한기: intent_confidence.estimator.rate_limit_step (ċ_max = tier1_cbf_params 파생값)
  - 반경 사상 r(c) = r_min + (1 − c)(r_max − r_min), 집행 반경 (1 + β)·r (scenario_params.enforced_radius)
  - Tier 1: tier1_filter.cbf_qp.cbf_qp_velocity_modulated (집행 반경과 그 변화율)
  - 명목 입력: waypoint_follower 와 같은 비례 추종(k_p 0.6 /s, u_max 0.5 m/s), 목표 = 소파 관측 지점
  - 기체: 속도 1 차 지연(명목 시정수 0.25 s = 1/γ), 위치 적분. 안전 루프 20 Hz.
가정(비행과 다른 점): 지시 대상이 처음부터 보여 s1 = 1 − H 가 일정, 검출 · 추정 오차 없음, 사용자 정지.
성공 = 관측 지점 0.5 m 안 도달(작업 성공 판정과 같은 허용치). 비행 셀(신호 약 0.1 · 0.3 · 0.6)과 겹치는 점으로 검증한다.

실행: .venv/bin/python paper/ijcas_r1/analysis/entropy_sim/sim_entropy.py → 같은 폴더 sim_entropy.csv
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

DT = 0.05          # 안전 루프 주기 [s]
SUB = 10           # 기체 적분 세분
K_P = 0.6          # waypoint_follower k_p [1/s]
T_END = 60.0       # 에피소드 상한 [s]
TOL = 0.5          # 관측 지점 도달 허용 [m]


def episode(s1, sens='nominal', c0=0.0, s2=1.0):
    p = tier1_cbf_params('S6', sens)
    r_min, r_max, gamma, u_max, beta, cdot = (p[k] for k in ('r_min', 'r_max', 'gamma', 'u_max',
                                                               'brake_buffer_ratio', 'dot_c_max'))
    lr = _SCENARIOS['livingroom']
    user = np.array(lr['world'], float)
    spawn = np.array(lr['spawn'], float)
    vp = np.array(expected_vantage_local('S6'), float) + spawn
    pos = spawn + np.array([0.0, 0.0, 1.5])      # 이륙 뒤 정지비행 고도(관측 지점과 같은 높이)
    vel = np.zeros(3)
    c = c0
    tau = 1.0 / gamma
    radii, dmin, t, reached = [], np.inf, 0.0, None
    c_raw = compute_g(GInputs(s1=s1, s2=s2, s3=0.0, s3_structural=True))
    while t < T_END:
        c_prev = c
        c = rate_limit_step(c_raw, c, DT, cdot)
        r = r_min + (1.0 - c) * (r_max - r_min)
        r_dot = -(r_max - r_min) * (c - c_prev) / DT
        R, R_dot = enforced_radius(r, beta), (1.0 + beta) * r_dot
        e = vp - pos
        u_nom = K_P * e
        n = np.linalg.norm(u_nom)
        if n > u_max:
            u_nom *= u_max / n
        u, _ = cbf_qp_velocity_modulated(u_nom, pos, user, R, R_dot, gamma, u_max)
        for _ in range(SUB):
            vel += (u - vel) * (DT / SUB) / tau
            pos += vel * (DT / SUB)
        t += DT
        radii.append(r)
        dmin = min(dmin, float(np.linalg.norm(pos - user)))
        if reached is None and np.linalg.norm(pos - vp) < TOL:
            reached = t
    return {'s1': s1, 'c_final': c, 'mean_radius': float(np.mean(radii)), 'success': reached is not None,
            't_reach': reached, 'closest_user': dmin, 'min_clear': dmin - r_min}


def main():
    rows = [episode(round(s, 3)) for s in np.arange(0.0, 1.0001, 0.025)]
    out = Path(__file__).with_name('sim_entropy.csv')
    with out.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(f"s1={r['s1']:.3f} c={r['c_final']:.3f} rbar={r['mean_radius']:.3f} "
              f"success={r['success']} t={r['t_reach']} closest={r['closest_user']:.3f}")
    print('wrote', out)


if __name__ == '__main__':
    main()
