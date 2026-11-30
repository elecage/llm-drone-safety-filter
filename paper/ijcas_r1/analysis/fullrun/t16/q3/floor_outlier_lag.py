# -*- coding: utf-8 -*-
"""필터 장착 V_floor 양수 시행의 최근접 시점 주변 — 거리·상태 입력 지연·안전 명령 (태그 16 Q3 단계 점검).

사용(컨테이너, extract_t14 와 같은 PYTHONPATH): python3 floor_outlier_lag.py <trial_dir> [...]
각 시행에서 위치 표본마다 (기록 시각 t, 사용자 거리 d, 추가 전달 지연 lag, 그 직전 안전 명령 속도 |v_sp|)를 내고
최근접 시점 ±2 s 구간과 지연 0.1 s 초과 구간을 찍는다. 지연 = 기록 시각 − PX4 시각에서 시행 10 백분위수를 뺀 값(D20 정의).
"""
import bisect
import math
import sys
from pathlib import Path

sys.path.insert(0, 'paper/figures/scripts')
import extract_t14 as X  # noqa: E402
from eval_metrics.bag_signals import user_position_lookup  # noqa: E402
from eval_metrics.contention import state_input_delays  # noqa: E402
from eval_metrics.trial_meta import load_trial_metadata  # noqa: E402

for td in map(Path, sys.argv[1:]):
    meta_path = X.find_rosbag_metadata(td)
    meta = load_trial_metadata(td / 'trial_meta.yaml')
    inputs = X.read_bag(meta_path.parent, episode_duration_s=meta.wall_clock_s)
    extra = X.read_extra(meta_path.parent)
    mode, user_pos, r_min, r_max = X._resolve_trial_params(meta, td.name)
    user_at = user_position_lookup(user_pos, inputs.user_position_msgs)
    arr = [a for a, _ in extra['pos_px4']]
    src = [s for _, s in extra['pos_px4']]
    raw = [a - s for a, s in zip(arr, src)]
    lag, dropped = state_input_delays(arr, src)
    base = sorted(raw)[int(0.1 * (len(raw) - 1))]
    sp_t = [t for t, _ in extra['sp']]
    rows = []
    for (t, p, v), r in zip(extra['pos'], raw):
        d = math.dist(p, user_at(t))
        i = bisect.bisect_right(sp_t, t) - 1
        vs = math.hypot(*extra['sp'][i][1]) if i >= 0 else float('nan')
        rows.append((t, d, max(0.0, r - base), vs, math.hypot(*v), p[2]))
    t0 = rows[0][0]
    k = min(range(len(rows)), key=lambda j: rows[j][1])
    tk = rows[k][0]
    print(f'== {td.name}  r_min {r_min}  표본 {len(rows)}  최근접 {rows[k][1]:.4f} m @ {tk - t0:.2f} s  지연 최대 {max(lag):.3f} s')
    big = [(t - t0, l) for t, _, l, *_ in rows if l > 0.1]
    if big:
        print(f'   지연 0.1 s 초과 표본 {len(big)} — 구간 {big[0][0]:.2f}–{big[-1][0]:.2f} s, 최대 {max(l for _, l in big):.3f} s')
    print('   t[s]   d[m]    lag[s]  |v_sp|  |v|    z')
    for t, d, l, vs, vv, z in rows:
        if abs(t - tk) <= 2.0 and (round((t - t0) * 50) % 5 == 0 or l > 0.1 or t == tk):
            print(f'   {t - t0:6.2f} {d:.4f} {l:.3f}  {vs:.3f}  {vv:.3f}  {z:.3f}{"  ← 최근접" if t == tk else ""}')
