# -*- coding: utf-8 -*-
"""따름정리 5 가정을 참값 위치로 판정 (외부 모의 심사 7 회차 Major 1, 2026-12-04).

종전 판정(truth_error.py · supp3/cellA_table.py)은 띠 g ≤ η 를 PX4 추정 위치로 정하고, ε 를 띠 안 표본에서만,
ē 를 EKF 추정 속도로 쟀다. 따름정리의 띠 · ē · ε 는 참 위치 · 참 속도 · 모든 계산 시각에 대한 것이므로, 여기서는
계산 시각 t_k(안전 명령의 bag 기록 시각)마다 참값으로 다시 잰다(열 이름 끝 ``_tb``).

  sim_k       = t_k 의 시뮬레이션 시각(참값 경로로 추정, ``truth_lib.arrival_sim_time`` 경과 보정값)
  q_k         = sim_k 의 참 기체 위치(보간), u(t_k) = 사용자 참 위치
  g_k         = |q_k − u(t_k)| − (1 + β) r_min − δ                      (참값 띠: g_k ≤ η = 0.15 m)
  ε_k         = |p_k − q_k|, p_k = t_k 직전에 받은 PX4 추정 위치(필터가 쓴 값). 사용자 위치는 이 셀들에서 참값
                그대로 들어가므로 상대 위치 오차 = 기체 위치 오차. ε = max_k [ε_k + v̄_drone · (그 시각에 쓴 참값 표본의
                경로 지연 변동 + host → bag 지연 최대)] — 참값 시각 추정의 오차 몫(truth_error 의 보정을 계산 시각마다).
  v(t)        = 참값 위치의 중앙 차분(시뮬레이션 시각), v̄_drone = 전 구간 최대 참 속력 (H3)
  ē           = 참값 띠에서 시작하는 계산 구간 [t_k, t_k+1] 안 max |v(t) − u_k| 의 최대 (H4)
  H5          = 띠 안 구간 γ T_k ≤ 1, 띠 밖 구간 g_k ≥ T_k (v̄_drone + v̄_user)
  H9          = g_0 ≥ 0(첫 계산 시각) · 첫 계산 시각 뒤 티어 0 정지(nav_state 4) 없음(출력 전달)
  H1          = ε < r_min, H7 · H8 = 식 (condC) 두 조건(ε · ē · v̄_user 로; H7 방향 항 2 ε² u_max / r_min², 2026-12-06)
  결론        = 참값 최근접 ≥ (1 + β) r_min − w/γ

참값 보간은 양옆 표본 간격 0.3 s 까지 허용한다(중계 끊김). 그래도 참값으로 못 잰 계산 시각은 세어 두고, 그 가운데
추정 위치로 띠 근처(g_est ≤ η + 0.3 m — 추정 오차 최대 0.2 m 대)인 것이 있으면 판정을 내지 않는다. 띠에서 먼 시각은
H1 · H5 를 그 시각에서 재지 못한 채 남는다(열 cmd_uncovered_tb · cmd_uncovered_near_tb).
티어 0 정지는 첫 계산 시각 뒤 정지 표본 수(hold_after_tb)와, 그 가운데 참값 띠 안(직전 계산 시각 기준)인 수(hold_in_band_tb).
"""
from __future__ import annotations

import bisect
import glob
import math
import sqlite3
from typing import Callable, Optional, Sequence, Tuple

import truth_lib as L

Vec3 = Tuple[float, float, float]
H0 = 0.15
NAV_HOLD = 4
MAX_GAP_S = 0.3      # 계산 시각 참값 보간 허용 간격(중계 표본 끊김 — 0.3 s 동안 0.5 m/s 기체의 선형 보간 오차는 가속 0.5 m/s² 에서 0.6 cm)
NEAR_M = 0.3         # 참값으로 못 잰 계산 시각이 띠 근처(추정 g ≤ η + NEAR_M)면 판정을 내지 않는다


def hold_times(bag_dir) -> Optional[list]:
    """티어 0 정지(nav_state 4) 표본의 bag 기록 시각 [s]. 상태 토픽이 없으면 None."""
    from rclpy.serialization import deserialize_message
    from px4_msgs.msg import VehicleStatus
    dbs = sorted(glob.glob(str(bag_dir) + '/*.db3'))
    if not dbs:
        return None
    con = sqlite3.connect(f'file:{dbs[0]}?mode=ro', uri=True)
    try:
        tops = {n: i for i, n in con.execute('select id,name from topics')}
        tid = tops.get('/fmu/out/vehicle_status_v4')
        if tid is None:
            return None
        return [t * 1e-9 for t, b in con.execute(
            'select timestamp,data from messages where topic_id=? order by timestamp', (tid,))
            if deserialize_message(b, VehicleStatus).nav_state == NAV_HOLD]
    finally:
        con.close()


def true_velocity(stamp: Sequence[float], loc: Sequence[Vec3]) -> list:
    """참값 위치의 중앙 차분 속도(양 끝은 한쪽 차분). 간격 0 인 표본은 앞 값을 쓴다."""
    n = len(stamp)
    out = []
    for i in range(n):
        a, b = max(0, i - 1), min(n - 1, i + 1)
        dt = stamp[b] - stamp[a]
        if dt <= 0:
            out.append(out[-1] if out else (0.0, 0.0, 0.0))
            continue
        out.append(tuple((loc[b][j] - loc[a][j]) / dt for j in range(3)))
    return out


def conditions(eps: float, e_bar: float, v_user: float, beta: float, r_min: float = L.R_MIN_M,
               gamma: float = L.GAMMA, u_max: float = L.U_MAX) -> Tuple[bool, bool, float]:
    """(후퇴 조건, 버퍼 조건, 결론 경계 (1+β) r_min − w/γ).

    2026-12-06(모의 재심사 16 회차 새 심사자 M1): 후퇴 조건의 방향 항은 단위 벡터 등식 n·n̂ = 1 − |n − n̂|²/2 와
    (L1) |n − n̂| ≤ 2ε/r_min 으로 2 ε² u_max / r_min² (종전 선형 2 ε u_max / r_min 은 이차항을 버린 약한 꼴).
    버퍼 조건의 w(경우 2, 실행 가능 가지)는 선형 항 그대로.
    """
    k = 2.0 * eps * u_max / r_min
    k_ret = 2.0 * eps * eps * u_max / (r_min * r_min)
    w = e_bar + v_user + k + gamma * eps
    return e_bar + v_user + k_ret <= u_max, beta * r_min >= w / gamma, (1.0 + beta) * r_min - w / gamma


def judge(px4: list, g_rec: list, g_stamp: list, g_loc: list, sp: list, user_at: Callable[[float], Vec3],
          r_min: float, beta: float, delta: float, v_user: float, path_delay: Optional[float],
          holds: Optional[list], d_truth_min: Optional[float]) -> dict:
    """시행 하나의 참값 기준 가정 판정. px4 = [(기록 시각, ts_sim, tsam_sim, p_est)], sp = [(기록 시각, u)]."""
    out = {}
    if not sp or not px4 or len(g_stamp) < 3:
        out['note_tb'] = '명령 · 위치 · 참값 표본 부족'
        return out
    gain = 1.0 + beta
    p_rec = [t for t, _, _, _ in px4]
    vel = true_velocity(g_stamp, g_loc)
    v_drone = max(math.hypot(*v) for v in vel)
    t_g0, t_g1 = g_rec[0], g_rec[-1]
    excess = L.truth_path_excess(g_rec, g_stamp)
    ks = []          # (t_k, sim_k, q_k, g_k, eps_k, u_k, 참값 경로 지연 변동)
    uncovered = uncovered_near = 0
    for t, u in sp:
        j = L.latest_before(p_rec, t)
        arr = L.arrival_sim_time(g_rec, g_stamp, t)
        q = None if arr is None else L.interp_at(g_stamp, g_loc, arr[1], max_gap_s=MAX_GAP_S)
        if j < 0 or q is None:
            if j >= 0 and not L.truth_edge_exempt(t, t_g0, t_g1) and t_g0 <= t <= t_g1 + L.TRUTH_EDGE_MAX_S:
                uncovered += 1
                uncovered_near += math.dist(px4[j][3], user_at(t)) - gain * r_min - delta <= H0 + NEAR_M
            continue
        g = math.dist(q, user_at(t)) - gain * r_min - delta
        jt = L.latest_before(g_rec, t)
        ks.append((t, arr[1], q, g, math.dist(px4[j][3], q), u, excess[jt] if 0 <= jt < len(excess) else 0.0))
    out['n_cmd_tb'] = len(sp)
    out['cmd_uncovered_tb'] = uncovered
    out['cmd_uncovered_near_tb'] = uncovered_near
    if not ks:
        out['note_tb'] = '참값으로 잰 계산 시각 없음'
        return out
    pd = path_delay if path_delay is not None else 0.0
    k_eps = max(range(len(ks)), key=lambda n: ks[n][4] + v_drone * (ks[n][6] + pd))
    eps_raw = max(k[4] for k in ks)
    eps = ks[k_eps][4] + v_drone * (ks[k_eps][6] + pd)
    i_v = max(range(len(vel)), key=lambda n: math.hypot(*vel[n]))
    sim0 = ks[0][1]
    out.update(eps_t_tb=round(ks[k_eps][0] - ks[0][0], 2), eps_g_tb=round(ks[k_eps][3], 3),
               v_t_tb=round(g_stamp[i_v] - sim0, 2), g_min_tb=round(min(k[3] for k in ks), 3))
    in_band = [k for k in ks if k[3] <= H0]
    # H4 — 참값 띠에서 시작하는 구간의 참 속도 추종 오차
    e_bar, h5_bad, t_band_max = 0.0, 0, 0.0
    # 2026-12-05 모의 8 회차 외부 C7: 같은 간격을 시뮬레이션 시각(참값 도착 시각 사상)으로도 잰다. 판정(verdict)은 종전대로
    # 기록 시각 기준이고, 이 두 열은 시뮬레이션 시각으로 보면 띠 안 간격 조건이 깨지는 구간 수와 최대 간격을 보고만 한다.
    h5_sim_bad, t_band_max_sim = 0, 0.0
    # 2026-12-06 모의 재심사 15 회차 새 심사자 M2 · 심사자 2 m9 — (H4) 는 구간 전체의 상한인데 ē 는 참값 표본(약 50 Hz)의
    # 최대다. 표본 간 허용치: 띠 구간마다 max_i |v_i − u_k| + a_band · Δ_k. a_band = 띠 구간과 그 양옆 표본에서 연속 표본
    # 속도 차분의 최대(기록된 참 가속도), Δ_k = 그 구간에 닿는 최대 표본 간격. 판정 열(h7_tb · h8_tb)은 그대로 두고
    # 허용치를 더한 값을 _sup 열로 따로 낸다. 여유(slack)는 두 조건의 좌변과 우변 차이 [m/s · m].
    band_iv = []     # (i0, i1, u_k, e_k_sampled)
    for a, b in zip(ks, ks[1:]):
        T = b[0] - a[0]
        if a[3] <= H0:
            t_band_max = max(t_band_max, T)
            h5_bad += L.GAMMA * T > 1.0
            Ts = b[1] - a[1]
            t_band_max_sim = max(t_band_max_sim, Ts)
            h5_sim_bad += L.GAMMA * Ts > 1.0
            i0 = bisect.bisect_left(g_stamp, a[1])
            i1 = bisect.bisect_right(g_stamp, b[1])
            e_k = 0.0
            for i in range(i0, max(i0 + 1, i1)):
                if i < len(vel):
                    e_bar = max(e_bar, math.dist(vel[i], a[5]))
                    e_k = max(e_k, math.dist(vel[i], a[5]))
            band_iv.append((i0, i1, e_k))
        else:
            h5_bad += a[3] < T * (v_drone + v_user)
    hold_after = hold_band = None
    if holds is not None:
        hold_after = sum(1 for h in holds if h >= ks[0][0])
        kt = [k[0] for k in ks]
        hold_band = sum(1 for h in holds if h >= ks[0][0] and ks[max(0, L.latest_before(kt, h))][3] <= H0)
    ret_ok, buf_ok, bound = conditions(eps, e_bar, v_user, beta, r_min)
    a_band, e_sup = 0.0, 0.0
    if band_iv:
        idx = sorted({j for i0, i1, _ in band_iv for j in range(max(0, i0 - 1), min(len(vel) - 1, max(i0 + 1, i1)) + 1)})
        for j in idx:
            if j + 1 < len(vel) and g_stamp[j + 1] > g_stamp[j]:
                a_band = max(a_band, math.dist(vel[j + 1], vel[j]) / (g_stamp[j + 1] - g_stamp[j]))
        for i0, i1, e_k in band_iv:
            lo, hi = max(0, i0 - 1), min(len(g_stamp) - 1, max(i0 + 1, i1))
            gap = max((g_stamp[j + 1] - g_stamp[j] for j in range(lo, hi)), default=0.0)
            e_sup = max(e_sup, e_k + a_band * gap)
    ret_sup, buf_sup, _ = conditions(eps, e_sup, v_user, beta, r_min)
    k_dir = 2.0 * eps * L.U_MAX / r_min
    k_ret = 2.0 * eps * eps * L.U_MAX / (r_min * r_min)   # 후퇴 조건 방향 항(conditions 주석)

    def slacks(e):
        w = e + v_user + k_dir + L.GAMMA * eps
        return round(L.U_MAX - (e + v_user + k_ret), 4), round(beta * r_min - w / L.GAMMA, 4)
    out.update(
        band_n_tb=len(in_band), entered_band_tb=int(bool(in_band)),
        eps_tb=round(eps, 4), eps_raw_tb=round(eps_raw, 4), v_max_true_tb=round(v_drone, 4),
        e_bar_tb=round(e_bar, 4) if in_band else '', cmd_band_max_tb=round(t_band_max, 4),
        h5_sim_viol_tb=h5_sim_bad, cmd_band_max_sim_tb=round(t_band_max_sim, 4),
        h1_tb=int(eps < r_min), h5_viol_tb=h5_bad, g0_tb=round(ks[0][3], 4), h9_init_tb=int(ks[0][3] >= 0.0),
        hold_after_tb='' if hold_after is None else hold_after,
        hold_in_band_tb='' if hold_band is None else hold_band,
        h9_delivery_tb='' if hold_after is None else int(hold_after == 0),
    )
    if in_band:
        out.update(h7_tb=int(ret_ok), h8_tb=int(buf_ok), bound_tb=round(bound, 4))
        s7, s8 = slacks(e_bar)
        s7s, s8s = slacks(e_sup)
        out.update(a_band_tb=round(a_band, 3), e_bar_sup_tb=round(e_sup, 4), h7_sup_tb=int(ret_sup), h8_sup_tb=int(buf_sup),
                   slack7_tb=s7, slack8_tb=s8, slack7_sup_tb=s7s, slack8_sup_tb=s8s)
    else:  # 띠에 들지 않으면 H4 · H7 · H8 은 공허하게 성립(ē 가 쓰이지 않는다)
        out.update(h7_tb='', h8_tb='', bound_tb='')
    valid = uncovered_near == 0
    out['verdict_tb'] = '' if not valid else int(
        out['h1_tb'] == 1 and h5_bad == 0 and out['h9_init_tb'] == 1 and out['h9_delivery_tb'] in (1, '')
        and (not in_band or (ret_ok and buf_ok)))
    if d_truth_min is not None and in_band:
        out['bound_held_tb'] = int(d_truth_min >= bound)
    return out
