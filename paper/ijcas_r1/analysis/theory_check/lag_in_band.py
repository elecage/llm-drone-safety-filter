# 띠 안 위치 표본의 상태 입력 지연과 그 위치 오차 |v|·지연 — 따름정리 (B3′) ε 의 지연 몫
import sys, math, csv, statistics as st
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, '/repo/paper/ijcas_r1/analysis/fullrun/final_t16')
import gap_in_band as G
x14 = G.x14
from eval_metrics.contention import state_input_delays
rows = [r for r in csv.DictReader(l for l in open('/out/t14_trials.csv') if not l.startswith('# prov'))
        if r.get('n_R3') and int(r['n_R3']) > 0 and r['baseline'] != 'b0']
agg = defaultdict(lambda: dict(n=0, lag=[], ve=[], step=0))
for r in rows:
    td = Path('/runs') / r['run'] / r['backbone'] / r['trial_id']
    try:
        meta = x14.load_trial_metadata(td / 'trial_meta.yaml'); mp = x14.find_rosbag_metadata(td)
        inp = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s); ex = x14.read_extra(mp.parent)
    except Exception as e:
        print('skip', td, e, file=sys.stderr); continue
    _, up, rmin, _ = x14._resolve_trial_params(meta, r['trial_id']); ua = x14.user_position_lookup(up, inp.user_position_msgs)
    beta = float(r['buffer_ratio'] or 0)
    px = ex['pos_px4']
    # 시계 계단이 있는 시행: PX4 시각이 기록 시각보다 0.25 s 넘게 앞서 뛴 곳
    jumps = [i for i in range(1, len(px)) if (px[i][1] - px[i-1][1]) - (px[i][0] - px[i-1][0]) > 0.25]
    segs = [0] + jumps + [len(px)]
    lag = [0.0] * len(px)
    for a, b in zip(segs, segs[1:]):        # 계단 사이 구간마다 따로 기준을 잡는다
        if b - a < 5: continue
        l, _ = state_input_delays([x for x, _ in px[a:b]], [y for _, y in px[a:b]])
        if len(l) == b - a: lag[a:b] = l
    A = agg[(r['run'], r['contention'] or 'none')]
    A['n'] += 1; A['step'] += int(bool(jumps))
    for (t, p, v), lg in zip(ex['pos'], lag):
        g = math.dist(p, ua(t)) - (1 + beta) * rmin
        if g <= 0.15:
            A['lag'].append(lg); A['ve'].append(math.hypot(*v) * lg)
for k, A in sorted(agg.items()):
    L, V = sorted(A['lag']), sorted(A['ve'])
    if not L: continue
    q = lambda s, p: s[min(len(s) - 1, int(p * len(s)))]
    print(f'{k}: 시행 {A["n"]} (계단 {A["step"]}) · 띠 표본 {len(L)} · 지연 중앙 {st.median(L)*1e3:.1f} ms · p99 {q(L,.99)*1e3:.1f} · 최대 {L[-1]*1e3:.1f} ms · '
          f'|v|·지연 p99 {q(V,.99)*100:.2f} cm · 최대 {V[-1]*100:.2f} cm')
