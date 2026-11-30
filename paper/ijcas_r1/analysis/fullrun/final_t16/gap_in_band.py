# -*- coding: utf-8 -*-
"""따름정리 간격 조건 γ·T_k ≤ 1 점검 — 띠 안에서 안전 명령 간격이 1/γ 를 넘었는가.

따름정리(이론 초안 R3)는 안전 명령이 T_k 간격으로 유지될 때 γ·T_k ≤ 1 을 가정한다(γ = 4 /s → 0.25 s).
시행 전체의 안전 명령 간격 최대(`t14_trials.csv` safe_period_max)는 0.38 s 까지 나오지만, 조건이 문제
되는 것은 기체가 최소 마진 근처 띠(집행 최소 마진 위 h0 = 0.15 m 이내, g = d − (1+β) r_min ≤ h0)에 있을
때다. 시행마다 안전 명령 머리 시각(시뮬레이션 시간)의 연속 간격 가운데, 그 구간에 띠 안 위치 표본이 있는
것을 센다. 간격은 시뮬레이션 시간(도착 직전 `/clock` 내용) · bag 기록 시각 · 머리 시각(컨테이너 벽시계) 셋 다 적는다.

사용(컨테이너, 저장소 루트, extract_t14 와 같은 환경):
  python3 paper/ijcas_r1/analysis/fullrun/final_t16/gap_in_band.py \
      --trials paper/ijcas_r1/analysis/fullrun/final_t16/t14_trials.csv --results results/runs > gap_in_band.txt
"""
import argparse
import bisect
import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO / 'paper' / 'figures' / 'scripts'))
import extract_t14 as x14  # noqa: E402

GAMMA = 4.0
H0 = 0.15


def trial_gamma(scenario: str, tid: str) -> float:
    """시행의 CBF 이득 γ — 민감도 구성(gamma2 · gamma8 등)이면 그 값(Codex 리뷰 #633)."""
    from scenario_params.params import tier1_cbf_params
    return float(tier1_cbf_params(scenario, x14.ept._sensitivity_of(tid))['gamma'])


def trial_gaps(trial_dir: Path, beta: float, tid: str):
    meta = x14.load_trial_metadata(trial_dir / 'trial_meta.yaml')
    mp = x14.find_rosbag_metadata(trial_dir)
    inputs = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s)
    extra = x14.read_extra(mp.parent)
    _, user_pos, r_min, _ = x14._resolve_trial_params(meta, tid)
    user_at = x14.user_position_lookup(user_pos, inputs.user_position_msgs)
    pos = [(t, math.dist(p, user_at(t)) - (1.0 + beta) * r_min) for t, p, _ in extra['pos']]
    # 시뮬레이션 시간 = 안전 명령 도착 직전의 `/clock` 내용(timing_integrity 와 같은 대응). 머리 시각은 컨테이너
    # 벽시계라 시뮬레이터가 멈춰도 흐른다(2026-11-29 확인 — 2.06 s 머리 시각 공백 동안 /clock 은 0.42 s).
    tm = inputs.timing
    ck_idx, ck_val = list(tm.clock_arrival_idx), list(tm.clock_values_s)
    sim = []
    for a_idx in tm.safety_cmd_arrival_idx:
        q = bisect.bisect_left(ck_idx, a_idx) - 1
        sim.append(ck_val[q] if q >= 0 else None)
    sp = [(t, st, sv) for (t, st), sv in zip(extra['sp_stamp'], sim)]  # (bag t, 머리 시각, 시뮬 시간)
    out = []
    j = 0
    for (t0, s0, v0), (t1, s1, v1) in zip(sp, sp[1:]):
        while j < len(pos) and pos[j][0] < t0:
            j += 1
        k = j
        gmin = None
        while k < len(pos) and pos[k][0] <= t1:
            g = pos[k][1]
            gmin = g if gmin is None else min(gmin, g)
            k += 1
        if gmin is not None and gmin <= H0:
            dv = (v1 - v0) if (v0 is not None and v1 is not None and 0.0 <= v1 - v0 < 30.0) else None
            out.append((dv, t1 - t0, gmin, s1 - s0))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--trials', required=True)
    ap.add_argument('--results', default='results/runs')
    a = ap.parse_args()
    rows = [r for r in csv.DictReader(l for l in open(a.trials) if not l.startswith('# prov'))
            if r.get('n_R3') and int(r['n_R3']) > 0]
    agg = defaultdict(lambda: dict(n=0, nb=0, n_sim=0, n_bag=0, max_sim=0.0, max_bag=0.0, worst=None))
    for r in rows:
        td = Path(a.results) / r['run'] / r['backbone'] / r['trial_id']
        beta = float(r.get('buffer_ratio') or 0.0)
        try:
            gaps = trial_gaps(td, beta, r['trial_id'])
        except Exception as e:  # noqa: BLE001 — 손상 bag 은 건너뛰고 센다
            print(f'건너뜀 {td}: {e}', file=sys.stderr)
            continue
        gamma = trial_gamma(r['scenario'], r['trial_id'])
        key = (r['run'], r['contention'] or 'none', r['baseline'], r.get('sensitivity') or 'nominal')
        A = agg[key]
        A['n'] += 1
        A['nb'] += len(gaps)
        big_sim = [g for g in gaps if g[0] is not None and g[0] * gamma > 1.0]
        big_bag = [g for g in gaps if g[1] * gamma > 1.0]
        A['gamma'] = gamma
        A['n_sim'] += int(bool(big_sim))
        A['n_bag'] += int(bool(big_bag))
        for g in big_sim:
            if g[0] > A['max_sim']:
                A['max_sim'] = g[0]
                A['worst'] = (r['trial_id'], r['backbone'], round(g[0], 3), round(g[1], 3), round(g[2], 3))
        A['max_bag'] = max([A['max_bag']] + [g[1] for g in gaps])
        A['max_sim_all'] = max([A.get('max_sim_all', 0.0)] + [g[0] for g in gaps if g[0] is not None])
        A['max_hdr'] = max([A.get('max_hdr', 0.0)] + [g[3] for g in gaps])
    print(f'# 띠 = g ≤ {H0} m (g = d − (1+β) r_min), 조건 γ T_k ≤ 1 — γ 는 시행 구성 값(명목 {GAMMA}/s → {1 / GAMMA:.2f} s)')
    print('# run · 경합 · 기준선: 띠 진입 시행 · 띠 안 명령 간격 수 · 위반 시행(sim 시각) · 위반 시행(bag 시각) · '
          '띠 안 간격 최대 sim · bag [s] · 최악(sim) 시행')
    for k in sorted(agg):
        A = agg[k]
        print(f'{k} γ={A.get("gamma", GAMMA):g} (한도 {1 / A.get("gamma", GAMMA):.3f} s): 시행 {A["n"]} · 간격 {A["nb"]} · 위반 sim {A["n_sim"]} · bag {A["n_bag"]} · '
              f'최대 sim {A.get("max_sim_all", 0.0):.3f} · bag {A["max_bag"]:.3f} · 머리 시각 {A.get("max_hdr", 0.0):.3f} · 최악 위반 {A["worst"]}')


if __name__ == '__main__':
    main()
