# [철회 2026-11-29 — Codex 리뷰 #634 P1] /clock 은 px4_clock_bridge_node.py 가 이 위치 스트림의 timestamp 를 다시 낸 것이라
# 독립 시계가 아니다. 위치 메시지 전달 지연이 /clock 에도 똑같이 실려 상쇄되므로, 아래 계산은 메시지 순서만 잰다.
# 결과(lag_sim_clock.txt)를 근거로 쓰지 않는다. 대체 측정 = 보조 셀 T-B(참값 자세, 기록부 §13.10 · ADR-0051 D35).
# 띠 안 위치 표본의 상태 입력 지연을 시뮬레이션 시계로 다시 잰다 — lag_in_band.py 의 9.4 cm 최대 확인용.
#
# lag_in_band.py 는 지연 = (bag 기록 시각 − PX4 시각) 으로 잰다. bag 기록 시각은 컨테이너 벽시계라,
# 시뮬레이션이 벽시계보다 느리게 돌거나(실시간 비율 < 1) VM 이 멈췄다 따라잡으면 전달 지연이 없어도 값이 커진다.
# 여기서는 위치 메시지가 도착한 순서 직전에 기록된 /clock 내용(시뮬레이션 시각)을 도착 시각으로 쓴다:
#   지연_sim = clock(도착 직전) − PX4 시각 − 기준(시행별 10 백분위, 두 시계 원점 차 제거)
# 두 값을 같은 표본에서 나란히 보고, 위치 오차 |v| × 지연 의 최대 표본마다 두 지연과 가장 가까운 시계 계단까지의 거리를 적는다.
# 입력: /out/t14_trials.csv(태그 16 정본), /runs(Mac mini results/runs). lag_in_band.py 와 같은 시행 · 띠 기준.
import sys, math, csv, bisect, statistics as st
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, '/repo/paper/ijcas_r1/analysis/fullrun/final_t16')
import gap_in_band as G
x14 = G.x14
from eval_metrics.contention import state_input_delays

rows = [r for r in csv.DictReader(l for l in open('/out/t14_trials.csv') if not l.startswith('# prov'))
        if r.get('n_R3') and int(r['n_R3']) > 0 and r['baseline'] != 'b0']
agg = defaultdict(lambda: dict(n=0, wall=[], sim=[], vw=[], vs=[], vc=[], bad=0, badtr=0))
top = []
for r in rows:
    td = Path('/runs') / r['run'] / r['backbone'] / r['trial_id']
    try:
        meta = x14.load_trial_metadata(td / 'trial_meta.yaml'); mp = x14.find_rosbag_metadata(td)
        inp = x14.read_bag(mp.parent, episode_duration_s=meta.wall_clock_s); ex = x14.read_extra(mp.parent)
    except Exception as e:
        print('skip', td, e, file=sys.stderr); continue
    _, up, rmin, _ = x14._resolve_trial_params(meta, r['trial_id']); ua = x14.user_position_lookup(up, inp.user_position_msgs)
    beta = float(r['buffer_ratio'] or 0)
    tm = inp.timing
    px, pidx = list(tm.position_px4_ts_s), list(tm.position_arrival_idx)
    ci, cv = list(tm.clock_arrival_idx), list(tm.clock_values_s)
    if len(px) != len(ex['pos']) or not ci:
        print('skip-len', td, len(px), len(ex['pos']), len(ci), file=sys.stderr); continue
    # 벽시계 지연 (lag_in_band.py 와 같은 계단 분할)
    pw = ex['pos_px4']
    jumps = [i for i in range(1, len(pw)) if (pw[i][1] - pw[i-1][1]) - (pw[i][0] - pw[i-1][0]) > 0.25]
    segs = [0] + jumps + [len(pw)]
    lw = [0.0] * len(pw)
    for a, b in zip(segs, segs[1:]):
        if b - a < 5: continue
        l, _ = state_input_delays([x for x, _ in pw[a:b]], [y for _, y in pw[a:b]])
        if len(l) == b - a: lw[a:b] = l
    # 시뮬레이션 시계 지연
    raw = []
    for k, ai in enumerate(pidx):
        j = bisect.bisect_left(ci, ai) - 1
        raw.append(None if j < 0 else cv[j] - px[k])
    ok = sorted(x for x in raw if x is not None)
    if not ok: continue
    med = ok[len(ok) // 2]
    # /clock 에 벽시계 원점 값이 실린 메시지(시계 계단 직후에 나타남)는 지연이 아니므로 빼고 센다 — state_input_delays 의 max_dev 와 같은 30 s
    bad = [x is not None and abs(x - med) > 30.0 for x in raw]
    ok = sorted(x for x, b in zip(raw, bad) if x is not None and not b)
    base = ok[int(0.10 * (len(ok) - 1))]
    ls = [None if (x is None or b) else max(0.0, x - base) for x, b in zip(raw, bad)]
    jt = [pw[i][0] for i in jumps]
    # 보수적 상계: 위치가 도착하기 직전의 /clock 값은 도착 순간의 시뮬레이션 시각보다 최대 한 기록 주기 이르다.
    dc = sorted(b - a for a, b in zip(cv, cv[1:]) if 0 < b - a < 1.0)
    clk = dc[len(dc) // 2] if dc else 0.02
    A = agg[(r['run'], r['contention'] or 'none')]; A['n'] += 1; A['bad'] += sum(bad); A['badtr'] += int(any(bad))
    for k, ((t, p, v), a, b) in enumerate(zip(ex['pos'], lw, ls)):
        if b is None: continue
        g = math.dist(p, ua(t)) - (1 + beta) * rmin
        if g > 0.15: continue
        sp = math.hypot(*v)
        A['wall'].append(a); A['sim'].append(b); A['vw'].append(sp * a); A['vs'].append(sp * b); A['vc'].append(sp * (b + clk))
        dj = min((abs(t - x) for x in jt), default=float('inf'))
        top.append((sp * a, sp * b, a, b, sp, g, dj, r['run'], r['trial_id'][:60], t - ex['pos'][0][0]))
q = lambda s, p: s[min(len(s) - 1, int(p * len(s)))]
for k, A in sorted(agg.items()):
    if not A['sim']: continue
    W, S, VW, VS, VC = (sorted(A[x]) for x in ('wall', 'sim', 'vw', 'vs', 'vc'))
    print(f'{k}: 시행 {A["n"]} (벽시계 원점 /clock 으로 뺀 표본 {A["bad"]}, 시행 {A["badtr"]}) · 띠 표본 {len(S)} · 지연(벽시계) p99 {q(W,.99)*1e3:.1f} · 최대 {W[-1]*1e3:.1f} ms'
          f' | 지연(시뮬 시계) 중앙 {st.median(S)*1e3:.1f} · p99 {q(S,.99)*1e3:.1f} · 최대 {S[-1]*1e3:.1f} ms'
          f' | |v|·지연 p99 벽 {q(VW,.99)*100:.2f} 시뮬 {q(VS,.99)*100:.2f} · 최대 벽 {VW[-1]*100:.2f} 시뮬 {VS[-1]*100:.2f} cm | 기록 주기 더한 상계 p99 {q(VC,.99)*100:.2f} · 최대 {VC[-1]*100:.2f} cm')
print('\n벽시계 |v|·지연 상위 12 표본 (위치 오차 벽 · 시뮬 cm, 지연 벽 · 시뮬 ms, 속도 m/s, 띠 g m, 가장 가까운 시계 계단까지 s, 시행, 시작 뒤 s)')
for z in sorted(top, reverse=True)[:12]:
    print(f'  {z[0]*100:.2f} · {z[1]*100:.2f} cm | {z[2]*1e3:.0f} · {z[3]*1e3:.0f} ms | v {z[4]:.3f} | g {z[5]:.3f} | 계단까지 {z[6]:.2f} s | {z[7]}/{z[8]} @ {z[9]:.1f} s')
print('\n시뮬 시계 |v|·지연 상위 8 표본')
for z in sorted(top, key=lambda z: z[1], reverse=True)[:8]:
    print(f'  {z[0]*100:.2f} · {z[1]*100:.2f} cm | {z[2]*1e3:.0f} · {z[3]*1e3:.0f} ms | v {z[4]:.3f} | g {z[5]:.3f} | 계단까지 {z[6]:.2f} s | {z[7]}/{z[8]} @ {z[9]:.1f} s')
