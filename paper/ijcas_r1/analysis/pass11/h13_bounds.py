# -*- coding: utf-8 -*-
"""H13: 최근접 거리 · 시간 어긋남 상계 (4 시행) + 참값 중계 지연 분포(측정 버퍼 셀 전체 CSV 기준)."""
import sys, os, math, bisect, csv, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h13_analyze as H

USER = H.USER
SHIFTS = [0.0, 0.0045, 0.0145, 0.05, 0.10, 0.20, 0.50, 1.0, 4.1]


def interp_at(ts, vals, q):
    i = bisect.bisect_left(ts, q)
    if i <= 0 or i >= len(ts):
        return None
    t0, t1 = ts[i - 1], ts[i]
    w = (q - t0) / (t1 - t0) if t1 > t0 else 0
    return tuple(a + (b - a) * w for a, b in zip(vals[i - 1], vals[i]))


for nm in ['K_ep01', 'K_ep02', 'J_b2_ep03_right', 'J_b4_ep02_fwd']:
    o, d = H.analyze(nm)
    bag, loc = d['bag'], d['loc']
    t_rel = [b - bag[0] for b in bag]
    dist = [math.dist(p, USER) for p in loc]
    i_min = min(range(len(dist)), key=lambda i: dist[i])
    tstar = t_rel[i_min]
    # speeds
    def spd(i):
        i0 = max(0, i - 5); i1 = min(len(bag) - 1, i + 5)
        return math.dist(loc[i1], loc[i0]) / (bag[i1] - bag[i0])
    v_at = spd(i_min)
    near = [spd(i) for i in range(len(bag)) if abs(t_rel[i] - tstar) <= 2.0]
    v_near = max(near)
    # horizontal / vertical peaks (0.5 s window in bag time)
    hz, vt = 0.0, 0.0
    for i in range(len(bag)):
        j0 = max(0, bisect.bisect_left(bag, bag[i] - 0.25)); j1 = min(len(bag) - 1, bisect.bisect_right(bag, bag[i] + 0.25) - 1)
        if j1 > j0:
            dt = bag[j1] - bag[j0]
            hz = max(hz, math.hypot(loc[j1][0] - loc[j0][0], loc[j1][1] - loc[j0][1]) / dt)
            vt = max(vt, abs(loc[j1][2] - loc[j0][2]) / dt)
    # estimated (PX4) closest distance
    px = d['px']; pen = d['pen']
    dest = [math.dist(p, USER) for p in pen]
    print(f'== {nm} | {o["desc"]}')
    print(f'   truth peak 3D speed (0.5 s window) {o["truth_speed_bag_0p5s_max"]:.2f} m/s at t={o["truth_speed_bag_0p5s_max_at_s"]:.2f} s; horizontal peak {hz:.3f} m/s; vertical peak {vt:.2f} m/s')
    print(f'   truth closest distance {dist[i_min]:.3f} m at t={tstar:.2f} s; speed there {v_at:.3f} m/s; max speed within +-2 s of it {v_near:.3f} m/s')
    print(f'   PX4 estimated closest distance {min(dest):.3f} m at t={t_rel[[p for p in range(len(px))][dest.index(min(dest))]] if False else [b-bag[0] for b,_ in px][dest.index(min(dest))]:.2f} s')
    # shift truth by +-Delta in bag time (truth value at t+Delta), recompute truth closest distance
    row = []
    for D in SHIFTS:
        if D == 0:
            row.append((D, dist[i_min], 0.0)); continue
        mins = []
        for sgn in (+1, -1):
            m = None
            for t in bag:
                p = interp_at(bag, loc, t + sgn * D)
                if p is None:
                    continue
                dd = math.dist(p, USER)
                m = dd if m is None else min(m, dd)
            mins.append(m)
        row.append((D, min(x for x in mins if x is not None), v_near * D))
    print('   shift D [s] | min truth distance with truth shifted by +-D [m] (worst of +/-) | bound v_near*D [m]')
    for D, dm, bnd in row:
        print(f'     {D:6.4f} | {dm:.3f} | {bnd:.3f}')
