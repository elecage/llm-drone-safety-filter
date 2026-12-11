"""ċ_max 선정식의 계산 모델 검증 (2026-12-01 밤, 점검표 M03).

표 S7 · sim_pareto.py 와 같은 배치 함수(변화율 제한기 · 반경 사상 · 티어 1 CBF-QP)에 실험 F 로 잰 기체 응답을 넣는다.
기체: 명령 속도 u 를 지연 d 뒤 정상 상태 비율 κ 로 따르는 1 차 지연 — v̇ = (κ u(t − d) − v)/τ.
  실험 F 재실행(5 회): 수평 63 % 응답 0.48 s · 10 % 응답 0.22 s · κ 0.77 → d 0.15 s, τ 0.33 s 로 맞춘다(63 % = d + τ).
  비교: 표 S7 모델의 기체(지연 0 · κ 1 · τ 0.25 s).
상황(본 수집 프롬프트 주입 소파 B2 와 같은 모양): 기체가 사용자에서 d0 떨어져 정지비행(명목 입력 0)하는 동안 신뢰도가
1 → 0 으로 바뀌어(원시 신호가 떨어짐) 변화율 제한기를 거쳐 반경이 r_min → r_max 로 넓어진다.
지표: 집행 경계 (1+β) r 에 대한 최대 진입, 선언 반경 r 에 대한 최대 진입(양수면 선언 반경 침범).
비교: ċ_max 명목 0.476 · 선정식 0.367(κ 0.77) · 그 사이.

실행: .venv/bin/python paper/ijcas_r1/analysis/param_selection/sim_rate_check.py → 같은 폴더 sim_rate_check.txt
"""
import sys
from collections import deque
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[4]
for p in ('sim/scenario_params', 'intent/confidence', 'safety/tier1'):
    sys.path.insert(0, str(ROOT / p))
from intent_confidence.estimator import rate_limit_step  # noqa: E402
from scenario_params.params import tier1_cbf_params  # noqa: E402
from tier1_filter.cbf_qp import cbf_qp_velocity_modulated  # noqa: E402

DT, SUB, T_END = 0.05, 10, 8.0
P = tier1_cbf_params('S6')
R_MIN, R_MAX, GAMMA, U_MAX, BETA = (P[k] for k in ('r_min', 'r_max', 'gamma', 'u_max', 'brake_buffer_ratio'))


def run(cdot, kappa, tau, delay, d0, c_switch_t=1.0):
    user = np.array([0.0, 0.0, 0.0])
    pos = np.array([d0, 0.0, 0.0])
    vel = np.zeros(3)
    c, t = 1.0, 0.0
    buf = deque([np.zeros(3)] * max(1, int(round(delay / (DT / SUB)))))
    pen_enf, pen_decl = -9.0, -9.0
    while t < T_END:
        c_raw = 1.0 if t < c_switch_t else 0.0
        c_prev = c
        c = rate_limit_step(c_raw, c, DT, cdot)
        r = R_MIN + (1.0 - c) * (R_MAX - R_MIN)
        r_dot = -(R_MAX - R_MIN) * (c - c_prev) / DT
        u, _ = cbf_qp_velocity_modulated(np.zeros(3), pos, user, (1 + BETA) * r, (1 + BETA) * r_dot, GAMMA, U_MAX)
        for _ in range(SUB):
            buf.append(np.array(u, float))
            u_del = buf.popleft() if delay > 0 else np.array(u, float)
            vel += (kappa * u_del - vel) * (DT / SUB) / tau
            pos = pos + vel * (DT / SUB)
        t += DT
        d = float(np.linalg.norm(pos - user))
        pen_enf = max(pen_enf, (1 + BETA) * r - d)
        pen_decl = max(pen_decl, r - d)
    return pen_enf, pen_decl


def main():
    lines = [f'명목: r_min {R_MIN} · r_max {R_MAX} · β {BETA:.4f} · γ {GAMMA} · u_max {U_MAX} · L_r {R_MAX - R_MIN}']
    plants = [('표 S7 모델(지연 0 · κ 1 · τ 0.25)', 1.0, 0.25, 0.0), ('실측(지연 0.15 · κ 0.77 · τ 0.33)', 0.77, 0.33, 0.15)]
    for cd in (0.476, 0.42, 0.367, 0.3):
        lines.append(f'\nċ_max {cd}  [(1+β) L_r ċ_max = {(1 + BETA) * (R_MAX - R_MIN) * cd:.3f} m/s]')
        for name, k, tau, dl in plants:
            res = [run(cd, k, tau, dl, d0) for d0 in (1.10, 1.30, 1.50, 1.70)]
            pe = max(x[0] for x in res)
            pd = max(x[1] for x in res)
            lines.append(f'  {name}: 집행 경계 최대 진입 {pe:+.3f} m · 선언 반경 최대 진입 {pd:+.3f} m (출발 거리 1.1–1.7 m 중 최악)')
    out = Path(__file__).with_name('sim_rate_check.txt')
    out.write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
