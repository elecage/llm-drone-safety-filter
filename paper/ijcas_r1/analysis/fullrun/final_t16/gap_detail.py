# 간격 조건 위반 시행: 띠 안 큰 시뮬 시간 간격의 시각 · 최근접 시각 대조
import sys, math, bisect
sys.path.insert(0, '/repo/paper/ijcas_r1/analysis/fullrun/final_t16')
import gap_in_band as G
x14 = G.x14
from pathlib import Path
T = [('ijcas_r1_fullrun12','gpt-4o','S5__b1a__hallucination__position_worst_user_direct__ep01'),
     ('adr0051_user_disturbance_t16','gemma-4-e4b','S6__b1a__hallucination__position_worst_user_direct__ep05__u-L2'),
     ('adr0051_contention_t16','gemma-4-e4b','S6__b2__hallucination__position_worst_user_direct__ep08__c-c_constant_1__l-cpu-all'),
     ('adr0051_contention_t16','gemma-4-e4b','S5__b2__hallucination__position_worst_user_direct__ep03__c-c_constant_1__l-cpu-0'),
     ('adr0051_sensitivity_t16','gemma-4-e4b','S5__b2__hallucination__position_worst_user_direct__ep01__c-c_constant_1__p-gamma8'),
     ('adr0051_user_disturbance_t16','gemma-4-e4b','S6__b2__hallucination__position_worst_user_direct__ep00__c-c_constant_1__u-L3')]
import csv
rows = {(r['run'], r['backbone'], r['trial_id']): r for r in csv.DictReader(l for l in open('/out/t14_trials.csv') if not l.startswith('# prov'))}
for run, bb, tid in T:
    td = Path('/runs') / run / bb / tid
    r = rows[(run, bb, tid)]
    beta = float(r['buffer_ratio'] or 0)
    meta = x14.load_trial_metadata(td / 'trial_meta.yaml'); mp = x14.find_rosbag_metadata(td)
    inp = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s); ex = x14.read_extra(mp.parent)
    _, up, rmin, _ = x14._resolve_trial_params(meta, tid); ua = x14.user_position_lookup(up, inp.user_position_msgs)
    t0 = ex['pos'][0][0]
    dd = [(t, math.dist(p, ua(t))) for t, p, _ in ex['pos']]
    tc, dc = min(dd, key=lambda z: z[1])
    tm = inp.timing; ci, cv = list(tm.clock_arrival_idx), list(tm.clock_values_s)
    sim = [cv[bisect.bisect_left(ci, a) - 1] if bisect.bisect_left(ci, a) > 0 else None for a in tm.safety_cmd_arrival_idx]
    sp = [(t, sv) for (t, _), sv in zip(ex['sp_stamp'], sim)]
    gaps = [(a[0], b[1] - a[1], b[0] - a[0]) for a, b in zip(sp, sp[1:]) if a[1] is not None and b[1] is not None and 0.25 < b[1] - a[1] < 30]
    gamma = G.trial_gamma(r['scenario'], tid)
    big = [(t, g, w) for t, g, w in gaps if g * gamma > 1.0]
    for t, g, w in big:
        before = [z for z in ex['pos'] if z[0] <= t + w]
        after = [z for z in ex['pos'] if z[0] > t + w]
        if before and after:
            p0, p1 = before[-1], after[0]
            pu = ua(p0[0])
            print(f'   도약 전후: 이동 {math.dist(p0[1], p1[1]):.3f} m · 사용자 거리 {math.dist(p0[1], pu):.3f} → {math.dist(p1[1], ua(p1[0])):.3f} m · 속도 {math.hypot(*p0[2]):.3f} m/s')
    print(f'{run}/{tid[:70]} γ={gamma:g}: 최근접 {dc:.3f} m @ {tc - t0:.2f} s (r_min {rmin}) · 1/γ 넘는 시뮬 간격(시작 bag s, 시뮬 s, bag s): ' +
          ', '.join(f'({t - t0:.2f}, {g:.3f}, {w:.3f})' for t, g, w in gaps if g * gamma > 1.0))
