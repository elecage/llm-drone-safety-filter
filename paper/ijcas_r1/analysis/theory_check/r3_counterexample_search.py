# -*- coding: utf-8 -*-
"""따름정리 R3′(이론 초안 4B 절) 수치 반례 탐색 — 증명 검증 보조(T16), 결론을 증명하지 않는다.

모델 = R3′ 의 가정 그대로:
  - 필터: 시각 t_k 에 측정 상대 위치 q̂_k 로 ĥ_k = ‖q̂_k‖ − (1+β) r_k, ρ_k = −γ ĥ_k + (1+β) ṙ_k,
    공칭 u_nom 을 {n̂ᵀu ≥ ρ_k} ∩ {‖u‖ ≤ u_max} 위로 정확히 사영(D11), ρ_k > u_max 이면 u_k = u_max n̂_k.
  - 반경: 신뢰도 c_k(변화율 ≤ ċ_max, 적대적 선택) → r_k = r(c_k)(affine), 기울기 ṙ_k 는 보정
    ṙ_k ≥ −κ (r_k − r_min), κ = min(γ, 1/(a T_c)).
  - 명령은 [t_k, t_{k+1}) 동안 유지(영차 유지), 주기 T_k 가변(띠 안에서는 γ T_k ≤ 1).
  - 실제 운동(세밀한 적분): q̇ = u_k + e(t) − v_user(t), ‖e‖ ≤ ē(띠 안), ‖v_user‖ ≤ v̄_user, ‖q̂ − q‖ ≤ ε.
  - 외란 방향은 매 적분 단계마다 최악 후보(사용자 쪽) 또는 무작위.
판정: 모든 시각 g(t) = d − (1+β) r_min ≥ −w/γ 인가(w = ē + v̄_user + 2ε u_max / r_min + γ ε).
"""
import math
import random
import sys

import numpy as np

R_MIN, R_MAX, BETA, GAMMA, U_MAX = 0.9, 1.8, 1.0 / 6.0, 4.0, 0.5
CDOT = U_MAX / ((1 + BETA) * (R_MAX - R_MIN))
T_C, A_EXP = 0.1, 3.0


def r_of(c):
    return R_MIN + (1 - c) * (R_MAX - R_MIN)


def unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else np.array([1.0, 0.0, 0.0])


def project(u_nom, n_hat, rho):
    """{n̂ᵀu ≥ ρ} ∩ {‖u‖ ≤ u_max} 위로 u_nom 의 정확한 사영(ρ ≤ u_max 가정)."""
    if n_hat @ u_nom >= rho and np.linalg.norm(u_nom) <= U_MAX:
        return u_nom
    # 1) 공 위 사영
    ub = u_nom if np.linalg.norm(u_nom) <= U_MAX else U_MAX * unit(u_nom)
    if n_hat @ ub >= rho:
        return ub
    # 2) 반공간 위 사영
    uh = u_nom + (rho - n_hat @ u_nom) * n_hat
    if np.linalg.norm(uh) <= U_MAX:
        return uh
    # 3) 평면 n̂ᵀu = ρ 과 구의 교원 위 최근점
    tang = u_nom - (n_hat @ u_nom) * n_hat
    rad = math.sqrt(max(U_MAX ** 2 - rho ** 2, 0.0))
    t = unit(tang) if np.linalg.norm(tang) > 1e-12 else unit(np.cross(n_hat, [0, 0, 1.0]) + 1e-9)
    return rho * n_hat + rad * t


def run(ebar, vuser, eps, rng, T_band=0.05, strategy='worst', steps=1500, sub=20):
    w = ebar + vuser + 2 * eps * U_MAX / R_MIN + GAMMA * eps
    kappa = min(GAMMA, 1.0 / (A_EXP * T_C))
    q = np.array([2.1, 0.0, 0.0]) + rng.uniform(-0.05, 0.05, 3)
    c, c_prev_msg, r_prev, t_msg = 0.0, 0.0, r_of(0.0), 0.0
    t = 0.0
    gmin = 1e9
    for k in range(steps):
        Tk = T_band * rng.uniform(0.5, 1.0) if strategy != 'longT' else (1.0 / GAMMA) * rng.uniform(0.9, 1.2)
        # 신뢰도: 적대적으로 1 을 향해(반경 축소) — 변화율 제한, T_c 계단
        if t - t_msg >= T_C - 1e-9:
            target = 1.0 if rng.random() < 0.9 else 0.0
            c = min(1.0, max(0.0, c + math.copysign(min(CDOT * T_C, abs(target - c)), target - c)))
            t_msg = t
        r_k = r_of(c)
        rdot = (r_k - r_prev) / max(T_C, 1e-9) if t == t_msg else 0.0
        rdot = max(rdot, -kappa * (r_k - R_MIN))
        r_prev = r_k if t == t_msg else r_prev
        # 측정 오차: 사용자 위치를 드론 반대쪽(거리 크게) + 옆으로
        d = np.linalg.norm(q)
        n = unit(q)
        lat = unit(np.cross(n, rng.normal(size=3)))
        if strategy == 'random':
            err = eps * unit(rng.normal(size=3)) * rng.uniform(0, 1)
        else:
            a = rng.uniform(0, 1)
            err = eps * (math.sqrt(1 - a * a) * n + a * lat)   # q̂ = q + err (거리 늘림 + 방향 틀기)
        qh = q + err
        nh = unit(qh)
        hhat = np.linalg.norm(qh) - (1 + BETA) * r_k
        rho = -GAMMA * hhat + (1 + BETA) * rdot
        u_nom = -U_MAX * nh + 0.3 * U_MAX * lat     # 사용자 쪽 공칭(적대적) + 접선
        u = U_MAX * nh if rho > U_MAX else project(u_nom, nh, rho)
        # 실제 운동: 주기 동안 세밀 적분
        in_band = (d - (1 + BETA) * R_MIN) <= 0.15
        dt = Tk / sub
        for _ in range(sub):
            n_now = unit(q)
            e = -ebar * n_now if in_band else -3 * ebar * n_now   # 띠 밖은 더 큰 오차 허용(가정 밖이지만 결론에 무관해야)
            if strategy == 'random':
                e = ebar * unit(rng.normal(size=3)) * rng.uniform(0, 1) if in_band else e
            vu = vuser * n_now                                    # 사용자가 드론 쪽으로
            q = q + dt * (u + e - vu)
            g = np.linalg.norm(q) - (1 + BETA) * R_MIN
            gmin = min(gmin, g + w / GAMMA)
        t += Tk
    return gmin, w


def main():
    rng = np.random.default_rng(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
    print('# 조건 안: (C) ē+v̄+2εu/r_min ≤ u_max, 버퍼 βr_min ≥ w/γ, 띠 안 γT ≤ 1. 값 = min_t (g + w/γ), 음수면 반례')
    cases = []
    for eps in (0.0, 0.02, 0.05):
        cap = BETA * R_MIN * GAMMA - (2 * eps * U_MAX / R_MIN + GAMMA * eps)   # 버퍼 조건이 허용하는 ē+v̄
        cap = min(cap, U_MAX - 2 * eps * U_MAX / R_MIN)                         # (C)
        for frac_e in (1.0, 0.5, 0.0):
            cases.append((frac_e * cap, (1 - frac_e) * cap, eps))
    worst = 1e9
    for ebar, vu, eps in cases:
        for strat in ('worst', 'random'):
            vals = [run(ebar, vu, eps, rng, strategy=strat)[0] for _ in range(8)]
            m = min(vals)
            worst = min(worst, m)
            print(f'ē={ebar:.3f} v̄={vu:.3f} ε={eps:.3f} {strat:6s}: min(g + w/γ) = {m:+.4f}')
    print(f'조건 안 전체 최솟값 {worst:+.4f} ({"반례 없음" if worst >= -1e-9 else "반례"})')
    print('# 조건 밖 대조(결론이 깨질 수 있어야 함)')
    for ebar, vu, eps, strat in [(0.55, 0.0, 0.0, 'worst'), (0.3, 0.2, 0.05, 'worst'), (0.2, 0.0, 0.0, 'longT')]:
        print(f'ē={ebar} v̄={vu} ε={eps} {strat}: min(g + w/γ) = {min(run(ebar, vu, eps, rng, strategy=strat)[0] for _ in range(4)):+.4f}')


if __name__ == '__main__':
    main()
